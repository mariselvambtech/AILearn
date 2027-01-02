"""
TDVC unit test suite for ``webai_playwright.memory_debugger``:
- Default-OFF opt-in gate (``memory_debug_enabled`` & ``allow_memory_debug=False``)
- Explicit ``allow_memory_debug=False`` overriding ``WEBAI_ALLOW_MEMORY_DEBUG=true``
- Decision 45 privacy fail-closed gate (``private_task``, ``_webai_private_task``,
  ``_webai_telemetry.private_task`` on page and context)
- ``get_heap_usage`` (mocked CDP, ``cdp_session_factory``, non-Chromium errors)
- ``take_heap_snapshot`` (CDP chunk streaming, ``max_bytes`` cap enforcement,
  ``HeapProfiler.disable`` + listener cleanup in ``finally:``, ``output_path``
  containment/traversal/directory/null-byte rejection, in-memory bounded preview)
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from unittest.mock import MagicMock

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CLIENT_ROOT = REPO_ROOT / "webai_playwright_python"
if str(CLIENT_ROOT) not in sys.path:
    sys.path.insert(0, str(CLIENT_ROOT))

from webai_playwright import memory_debugger  # noqa: E402


class FakeTelemetry:
    """Minimal telemetry stub exposing ``private_task``."""

    def __init__(self, private_task: bool = False) -> None:
        self.private_task = private_task


class FakeHeapCDPSession:
    """Mock Chromium CDP session supporting HeapUsage and HeapProfiler chunk streaming."""

    def __init__(
        self,
        *,
        heap_usage: Optional[Any] = None,
        chunks: Optional[List[str]] = None,
        fail_methods: Optional[Dict[str, Exception]] = None,
        use_off_only: bool = False,
        omit_on: bool = False,
    ) -> None:
        self.heap_usage = (
            {"usedSize": 2 * 1024 * 1024, "totalSize": 4 * 1024 * 1024}
            if heap_usage is None
            else heap_usage
        )
        self.chunks: List[str] = list(chunks) if chunks is not None else []
        self.fail_methods: Dict[str, Exception] = dict(fail_methods or {})
        self.calls: List[Tuple[str, Optional[Dict[str, Any]]]] = []
        self.listeners: Dict[str, List[Callable[[Dict[str, Any]], Any]]] = {}
        self.detached: bool = False
        self.removed_listeners: List[Tuple[str, Callable[..., Any]]] = []
        self._use_off_only = use_off_only
        if not omit_on:
            self.on = self._on  # type: ignore[method-assign]
        if use_off_only:
            self.off = self._remove_listener  # type: ignore[method-assign]
        else:
            self.remove_listener = self._remove_listener  # type: ignore[method-assign]

    def _on(self, event: str, callback: Callable[[Dict[str, Any]], Any]) -> None:
        self.listeners.setdefault(event, []).append(callback)

    def _remove_listener(self, event: str, callback: Callable[..., Any]) -> None:
        self.removed_listeners.append((event, callback))
        cbs = self.listeners.get(event, [])
        if callback in cbs:
            cbs.remove(callback)

    def emit(self, event: str, params: Dict[str, Any]) -> None:
        for cb in list(self.listeners.get(event, [])):
            cb(params)

    async def send(self, method: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        self.calls.append((method, dict(params) if params is not None else None))
        if method in self.fail_methods:
            raise self.fail_methods[method]
        if method == "Runtime.getHeapUsage":
            return self.heap_usage  # type: ignore[return-value]
        if method == "HeapProfiler.takeHeapSnapshot":
            for chunk in self.chunks:
                self.emit("HeapProfiler.addHeapSnapshotChunk", {"chunk": chunk})
            return {}
        return {}

    async def detach(self) -> None:
        self.detached = True


class FakeBrowserContext:
    """Mock Playwright BrowserContext optionally exposing ``new_cdp_session``."""

    def __init__(
        self,
        *,
        cdp_session: Optional[FakeHeapCDPSession] = None,
        cdp_error: Optional[Exception] = None,
        has_cdp: bool = True,
    ) -> None:
        self._cdp_session = cdp_session
        self._cdp_error = cdp_error
        self.cdp_requests: List[Any] = []
        if has_cdp:
            self.new_cdp_session = self._new_cdp_session  # type: ignore[method-assign]

    async def _new_cdp_session(self, page: Any) -> FakeHeapCDPSession:
        self.cdp_requests.append(page)
        if self._cdp_error is not None:
            raise self._cdp_error
        if self._cdp_session is None:
            self._cdp_session = FakeHeapCDPSession()
        return self._cdp_session


class FakePage:
    """Minimal mocked Playwright Page holding a BrowserContext."""

    def __init__(self, context: Optional[FakeBrowserContext] = None) -> None:
        self.context = context


# ---------------------------------------------------------------------------
# Opt-in Gate Tests (Default-OFF)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("env_val", "expected"),
    [
        (None, False),
        ("", False),
        ("0", False),
        ("false", False),
        ("no", False),
        ("off", False),
        ("invalid", False),
        ("1", True),
        ("true", True),
        ("TRUE", True),
        ("yes", True),
        ("on", True),
        ("  On  ", True),
    ],
)
def test_memory_debug_enabled_env_resolution(
    monkeypatch: pytest.MonkeyPatch,
    env_val: Optional[str],
    expected: bool,
) -> None:
    if env_val is None:
        monkeypatch.delenv("WEBAI_ALLOW_MEMORY_DEBUG", raising=False)
    else:
        monkeypatch.setenv("WEBAI_ALLOW_MEMORY_DEBUG", env_val)

    assert memory_debugger.memory_debug_enabled() is expected
    assert memory_debugger.memory_debug_enabled(None) is expected


def test_memory_debug_enabled_explicit_bool_overrides_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("WEBAI_ALLOW_MEMORY_DEBUG", "true")
    assert memory_debugger.memory_debug_enabled(False) is False

    monkeypatch.setenv("WEBAI_ALLOW_MEMORY_DEBUG", "false")
    assert memory_debugger.memory_debug_enabled(True) is True

    monkeypatch.delenv("WEBAI_ALLOW_MEMORY_DEBUG", raising=False)
    assert memory_debugger.memory_debug_enabled(True) is True
    assert memory_debugger.memory_debug_enabled(False) is False


@pytest.mark.asyncio
async def test_default_off_blocks_even_when_env_enabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("WEBAI_ALLOW_MEMORY_DEBUG", "true")
    session = FakeHeapCDPSession()
    ctx = FakeBrowserContext(cdp_session=session)
    page = FakePage(context=ctx)

    usage_default = await memory_debugger.get_heap_usage(page)
    snap_default = await memory_debugger.take_heap_snapshot(page)

    assert usage_default == {
        "ok": False,
        "error": "Memory debugging is disabled (allow_memory_debug=False).",
    }
    assert snap_default == {
        "ok": False,
        "error": "Memory debugging is disabled (allow_memory_debug=False).",
    }
    assert ctx.cdp_requests == []
    assert session.calls == []

    # Explicit None delegates to WEBAI_ALLOW_MEMORY_DEBUG=true
    usage_env = await memory_debugger.get_heap_usage(page, allow_memory_debug=None)
    assert usage_env["ok"] is True

    # Explicit False still blocks when env=true
    usage_explicit_false = await memory_debugger.get_heap_usage(page, allow_memory_debug=False)
    snap_explicit_false = await memory_debugger.take_heap_snapshot(page, allow_memory_debug=False)
    assert usage_explicit_false["ok"] is False
    assert snap_explicit_false["ok"] is False


# ---------------------------------------------------------------------------
# Decision 45 Privacy Gate Tests
# ---------------------------------------------------------------------------


def test_is_private_target_variants() -> None:
    ctx = FakeBrowserContext()
    page = FakePage(context=ctx)
    assert memory_debugger._is_private_target(page) is False
    assert memory_debugger._is_private_target(page, private_task=True) is True
    assert memory_debugger._is_private_target(None) is False
    assert memory_debugger._is_private_target(None, private_task=True) is True

    # Unconfigured MagicMock must not falsely trigger strict `is True` checks
    assert memory_debugger._is_private_target(MagicMock()) is False

    p_flag = FakePage(context=FakeBrowserContext())
    p_flag._webai_private_task = True  # type: ignore[attr-defined]
    assert memory_debugger._is_private_target(p_flag) is True

    p_tel = FakePage(context=FakeBrowserContext())
    p_tel._webai_telemetry = FakeTelemetry(private_task=True)  # type: ignore[attr-defined]
    assert memory_debugger._is_private_target(p_tel) is True

    ctx_flag = FakeBrowserContext()
    ctx_flag._webai_private_task = True  # type: ignore[attr-defined]
    assert memory_debugger._is_private_target(FakePage(context=ctx_flag)) is True

    ctx_tel = FakeBrowserContext()
    ctx_tel._webai_telemetry = FakeTelemetry(private_task=True)  # type: ignore[attr-defined]
    assert memory_debugger._is_private_target(FakePage(context=ctx_tel)) is True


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
async def test_privacy_gate_fails_closed_before_opt_in_and_cdp(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
) -> None:
    monkeypatch.setenv("WEBAI_ALLOW_MEMORY_DEBUG", "true")
    session = FakeHeapCDPSession(chunks=['{"snapshot":{}}'])
    ctx = FakeBrowserContext(cdp_session=session)
    page = FakePage(context=ctx)

    kw: Dict[str, Any] = {}
    if mode == "kwarg_private_task":
        kw["private_task"] = True
    elif mode == "page_attr":
        page._webai_private_task = True  # type: ignore[attr-defined]
    elif mode == "page_telemetry":
        page._webai_telemetry = FakeTelemetry(private_task=True)  # type: ignore[attr-defined]
    elif mode == "context_attr":
        ctx._webai_private_task = True  # type: ignore[attr-defined]
    elif mode == "context_telemetry":
        ctx._webai_telemetry = FakeTelemetry(private_task=True)  # type: ignore[attr-defined]

    expected = {
        "ok": False,
        "privacy_blocked": True,
        "error": "Memory debugging is disabled during private/auth-marked tasks (Decision 45).",
    }

    target_file = tmp_path / "blocked.heapsnapshot"
    for allow_val in (True, False):
        res_usage = await memory_debugger.get_heap_usage(
            page,
            allow_memory_debug=allow_val,
            **kw,
        )
        res_snap = await memory_debugger.take_heap_snapshot(
            page,
            output_path=target_file,
            allow_memory_debug=allow_val,
            allowed_roots=[tmp_path],
            **kw,
        )
        assert res_usage == expected
        assert res_snap == expected

    assert ctx.cdp_requests == []
    assert session.calls == []
    assert not target_file.exists()


# ---------------------------------------------------------------------------
# get_heap_usage Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_heap_usage_success_and_factory_variants() -> None:
    session = FakeHeapCDPSession(
        heap_usage={"usedSize": 2 * 1024 * 1024, "totalSize": 5 * 1024 * 1024}
    )
    ctx = FakeBrowserContext(cdp_session=session)
    page = FakePage(context=ctx)

    res = await memory_debugger.get_heap_usage(page, allow_memory_debug=True)
    assert res == {
        "ok": True,
        "usedSize": 2 * 1024 * 1024,
        "totalSize": 5 * 1024 * 1024,
        "used_mb": 2.0,
        "total_mb": 5.0,
    }
    assert isinstance(res["used_mb"], float)
    assert isinstance(res["total_mb"], float)
    assert session.calls == [("Runtime.getHeapUsage", None)]
    assert session.detached is True

    # Factory taking (page) and returning async session
    factory_session = FakeHeapCDPSession(heap_usage={"usedSize": 1024, "totalSize": 2048})

    async def async_factory(p: Any) -> FakeHeapCDPSession:
        assert p is page
        return factory_session

    res_factory = await memory_debugger.get_heap_usage(
        page,
        allow_memory_debug=True,
        cdp_session_factory=async_factory,
    )
    assert res_factory["ok"] is True
    assert res_factory["usedSize"] == 1024
    assert res_factory["totalSize"] == 2048
    assert res_factory["used_mb"] == pytest.approx(1024 / (1024 * 1024))
    assert res_factory["total_mb"] == pytest.approx(2048 / (1024 * 1024))
    # Caller-supplied factory sessions must not be forcefully detached
    assert factory_session.detached is False

    # Zero-arg sync factory
    zero_arg_session = FakeHeapCDPSession(heap_usage={"usedSize": 512, "totalSize": 1024})
    res_zero = await memory_debugger.get_heap_usage(
        page,
        allow_memory_debug=True,
        cdp_session_factory=lambda: zero_arg_session,
    )
    assert res_zero["ok"] is True
    assert res_zero["usedSize"] == 512


@pytest.mark.asyncio
async def test_get_heap_usage_degrades_cleanly_on_non_chromium_and_cdp_errors() -> None:
    # None page
    res_none = await memory_debugger.get_heap_usage(None, allow_memory_debug=True)
    assert res_none["ok"] is False
    assert "error" in res_none

    # Context without new_cdp_session (Firefox/WebKit simulation)
    non_chromium_page = FakePage(context=FakeBrowserContext(has_cdp=False))
    res_non_cr = await memory_debugger.get_heap_usage(non_chromium_page, allow_memory_debug=True)
    assert res_non_cr["ok"] is False
    assert "Chromium" in res_non_cr["error"] or "new_cdp_session" in res_non_cr["error"]

    # new_cdp_session raises
    err_ctx = FakeBrowserContext(cdp_error=NotImplementedError("CDP unsupported on WebKit"))
    res_err_ctx = await memory_debugger.get_heap_usage(FakePage(context=err_ctx), allow_memory_debug=True)
    assert res_err_ctx["ok"] is False
    assert "CDP unsupported on WebKit" in res_err_ctx["error"]

    # Runtime.getHeapUsage raises
    fail_sess = FakeHeapCDPSession(fail_methods={"Runtime.getHeapUsage": RuntimeError("Target closed")})
    res_fail_send = await memory_debugger.get_heap_usage(
        FakePage(context=FakeBrowserContext(cdp_session=fail_sess)),
        allow_memory_debug=True,
    )
    assert res_fail_send["ok"] is False
    assert "Target closed" in res_fail_send["error"]
    assert fail_sess.detached is True

    # Malformed CDP response payload
    bad_sess = FakeHeapCDPSession(heap_usage={"usedSize": True, "totalSize": "bad"})
    res_bad = await memory_debugger.get_heap_usage(
        FakePage(context=FakeBrowserContext(cdp_session=bad_sess)),
        allow_memory_debug=True,
    )
    assert res_bad["ok"] is False

    # Non-callable factory
    res_bad_factory = await memory_debugger.get_heap_usage(
        FakePage(),
        allow_memory_debug=True,
        cdp_session_factory="not-callable",
    )
    assert res_bad_factory["ok"] is False


# ---------------------------------------------------------------------------
# take_heap_snapshot Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_take_heap_snapshot_streams_chunks_to_file_and_cleans_up(tmp_path: Path) -> None:
    chunks = ['{"snapshot":{"title":"t"},', '"nodes":[1,2,3],', '"strings":["é"]}\n']
    session = FakeHeapCDPSession(chunks=chunks)
    ctx = FakeBrowserContext(cdp_session=session)
    page = FakePage(context=ctx)
    export_root = (tmp_path / "exports").resolve()

    res = await memory_debugger.take_heap_snapshot(
        page,
        output_path="nested/run1.heapsnapshot",
        allow_memory_debug=True,
        allowed_roots=[export_root],
    )

    expected_path = (export_root / "nested" / "run1.heapsnapshot").resolve()
    full_text = "".join(chunks)
    expected_bytes = len(full_text.encode("utf-8"))

    assert res["ok"] is True
    assert Path(res["path"]) == expected_path
    assert res["bytes"] == expected_bytes
    assert res["chunks"] == 3
    assert expected_path.read_bytes() == full_text.encode("utf-8")
    assert expected_path.stat().st_size == expected_bytes

    assert session.calls == [
        ("HeapProfiler.enable", None),
        ("HeapProfiler.takeHeapSnapshot", {"reportProgress": False}),
        ("HeapProfiler.disable", None),
    ]
    assert len(session.removed_listeners) == 1
    assert session.removed_listeners[0][0] == "HeapProfiler.addHeapSnapshotChunk"
    assert session.listeners.get("HeapProfiler.addHeapSnapshotChunk") == []
    assert session.detached is True


@pytest.mark.asyncio
async def test_take_heap_snapshot_in_memory_returns_bounded_preview(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    small_chunks = ["{\"a\":1}", "{\"b\":2}"]
    small_sess = FakeHeapCDPSession(chunks=small_chunks)
    small_page = FakePage(context=FakeBrowserContext(cdp_session=small_sess))

    res_small = await memory_debugger.take_heap_snapshot(
        small_page,
        output_path=None,
        allow_memory_debug=True,
    )
    assert res_small["ok"] is True
    assert res_small["path"] is None
    assert res_small["chunks"] == 2
    assert res_small["bytes"] == len("".join(small_chunks).encode("utf-8"))
    assert res_small["snapshot_preview"] == "".join(small_chunks)
    assert res_small["preview_truncated"] is False

    # Bounded preview when snapshot exceeds MAX_SNAPSHOT_PREVIEW_CHARS
    monkeypatch.setattr(memory_debugger, "MAX_SNAPSHOT_PREVIEW_CHARS", 10)
    big_chunks = ["0123456789", "ABCDEF"]
    big_sess = FakeHeapCDPSession(chunks=big_chunks)
    big_page = FakePage(context=FakeBrowserContext(cdp_session=big_sess))

    res_big = await memory_debugger.take_heap_snapshot(
        big_page,
        output_path=None,
        allow_memory_debug=True,
    )
    assert res_big["ok"] is True
    assert res_big["path"] is None
    assert res_big["bytes"] == 16
    assert res_big["chunks"] == 2
    assert res_big["snapshot_preview"] == "0123456789"
    assert res_big["preview_truncated"] is True


@pytest.mark.asyncio
async def test_take_heap_snapshot_enforces_max_bytes_and_validation(tmp_path: Path) -> None:
    export_root = (tmp_path / "exports").resolve()
    export_root.mkdir()
    page = FakePage(context=FakeBrowserContext())

    # Reject invalid max_bytes (bool, <= 0, non-int) BEFORE opening CDP
    for bad_max in (0, -10, True, False, "100", 1.5, None):
        res = await memory_debugger.take_heap_snapshot(
            page,
            allow_memory_debug=True,
            max_bytes=bad_max,  # type: ignore[arg-type]
        )
        assert res["ok"] is False
        assert "max_bytes" in res["error"]
    assert page.context.cdp_requests == []  # type: ignore[union-attr]

    # Exact cap boundary succeeds (multi-byte UTF-8: 4 bytes)
    exact_sess = FakeHeapCDPSession(chunks=["é", "é"])  # 2 + 2 = 4 UTF-8 bytes
    exact_res = await memory_debugger.take_heap_snapshot(
        FakePage(context=FakeBrowserContext(cdp_session=exact_sess)),
        output_path="exact.heapsnapshot",
        allow_memory_debug=True,
        max_bytes=4,
        allowed_roots=[export_root],
    )
    assert exact_res["ok"] is True
    assert exact_res["bytes"] == 4

    # Exceeding max_bytes stops cleanly, writes nothing, still disables HeapProfiler
    over_sess = FakeHeapCDPSession(chunks=["12345", "67890", "extra"])
    over_file = export_root / "over.heapsnapshot"
    over_res = await memory_debugger.take_heap_snapshot(
        FakePage(context=FakeBrowserContext(cdp_session=over_sess)),
        output_path=over_file,
        allow_memory_debug=True,
        max_bytes=8,
        allowed_roots=[export_root],
    )
    assert over_res["ok"] is False
    assert "max_bytes" in over_res["error"]
    assert not over_file.exists()
    assert [m for m, _ in over_sess.calls] == [
        "HeapProfiler.enable",
        "HeapProfiler.takeHeapSnapshot",
        "HeapProfiler.disable",
    ]
    assert over_sess.listeners.get("HeapProfiler.addHeapSnapshotChunk") == []
    assert over_sess.detached is True


@pytest.mark.asyncio
async def test_take_heap_snapshot_path_containment_and_rejections(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("WEBAI_EXPORT_ROOT", raising=False)
    export_root = (tmp_path / "exports").resolve()
    export_root.mkdir()
    outside_dir = (tmp_path / "outside").resolve()
    outside_dir.mkdir()
    existing_sub = export_root / "subdir"
    existing_sub.mkdir()

    ctx = FakeBrowserContext(cdp_session=FakeHeapCDPSession(chunks=["{}"]))
    page = FakePage(context=ctx)

    for bad_path in (
        "",
        "   ",
        "bad\x00snap.heapsnapshot",
        ".",
        "..",
        "nested/",
        "nested\\",
        existing_sub,
        export_root,
        "../outside/escape.heapsnapshot",
        str(outside_dir / "new_dir" / "escape.heapsnapshot"),
    ):
        res = await memory_debugger.take_heap_snapshot(
            page,
            output_path=bad_path,
            allow_memory_debug=True,
            allowed_roots=[export_root],
        )
        assert res["ok"] is False
        assert "error" in res

    assert not (outside_dir / "new_dir").exists()
    assert ctx.cdp_requests == []

    # Invalid allowed_roots also fails cleanly
    res_empty_roots = await memory_debugger.take_heap_snapshot(
        page,
        output_path="a.heapsnapshot",
        allow_memory_debug=True,
        allowed_roots=[],
    )
    assert res_empty_roots["ok"] is False

    # WEBAI_EXPORT_ROOT containment
    env_root = (tmp_path / "env_exports").resolve()
    monkeypatch.setenv("WEBAI_EXPORT_ROOT", str(env_root))
    res_env_escape = await memory_debugger.take_heap_snapshot(
        page,
        output_path=str(outside_dir / "escape.heapsnapshot"),
        allow_memory_debug=True,
    )
    assert res_env_escape["ok"] is False
    assert ctx.cdp_requests == []

    res_env_ok = await memory_debugger.take_heap_snapshot(
        page,
        output_path="snap.heapsnapshot",
        allow_memory_debug=True,
    )
    assert res_env_ok["ok"] is True
    assert Path(res_env_ok["path"]) == (env_root / "snap.heapsnapshot").resolve()

    # Default root falls back to <CLIENT_DIR>/recordings when env/allowed_roots omitted
    monkeypatch.delenv("WEBAI_EXPORT_ROOT", raising=False)
    default_dir = (tmp_path / "client_recordings").resolve()
    monkeypatch.setattr(memory_debugger, "DEFAULT_RECORDINGS_DIR", default_dir)
    res_default_dir = await memory_debugger.take_heap_snapshot(
        page,
        output_path="default.heapsnapshot",
        allow_memory_debug=True,
    )
    assert res_default_dir["ok"] is True
    assert Path(res_default_dir["path"]) == (default_dir / "default.heapsnapshot").resolve()


@pytest.mark.asyncio
async def test_take_heap_snapshot_cleanup_on_cdp_error_and_non_chromium(
    tmp_path: Path,
) -> None:
    # Error during HeapProfiler.takeHeapSnapshot still disables HeapProfiler & detaches via off()
    fail_sess = FakeHeapCDPSession(
        chunks=["partial"],
        fail_methods={"HeapProfiler.takeHeapSnapshot": RuntimeError("Snapshot aborted")},
        use_off_only=True,
    )
    out_file = tmp_path / "fail.heapsnapshot"
    res_fail = await memory_debugger.take_heap_snapshot(
        FakePage(context=FakeBrowserContext(cdp_session=fail_sess)),
        output_path=out_file,
        allow_memory_debug=True,
        allowed_roots=[tmp_path],
    )
    assert res_fail["ok"] is False
    assert "Snapshot aborted" in res_fail["error"]
    assert not out_file.exists()
    assert [m for m, _ in fail_sess.calls] == [
        "HeapProfiler.enable",
        "HeapProfiler.takeHeapSnapshot",
        "HeapProfiler.disable",
    ]
    assert len(fail_sess.removed_listeners) == 1
    assert fail_sess.detached is True

    # Non-Chromium page without new_cdp_session degrades cleanly
    non_cr = FakePage(context=FakeBrowserContext(has_cdp=False))
    res_non_cr = await memory_debugger.take_heap_snapshot(non_cr, allow_memory_debug=True)
    assert res_non_cr["ok"] is False

    # CDP session without .on() degrades cleanly
    no_on_sess = FakeHeapCDPSession(omit_on=True)
    res_no_on = await memory_debugger.take_heap_snapshot(
        FakePage(context=FakeBrowserContext(cdp_session=no_on_sess)),
        allow_memory_debug=True,
    )
    assert res_no_on["ok"] is False
    assert no_on_sess.detached is True


@pytest.mark.asyncio
async def test_take_heap_snapshot_factory_env_opt_in_and_disable_error_resilience(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("WEBAI_ALLOW_MEMORY_DEBUG", "yes")
    sess = FakeHeapCDPSession(
        chunks=['{"snapshot":{}}'],
        fail_methods={"HeapProfiler.disable": RuntimeError("Session already closing")},
    )
    page = FakePage()

    res = await memory_debugger.take_heap_snapshot(
        page,
        allow_memory_debug=None,
        cdp_session_factory=lambda _p: sess,
    )
    assert res["ok"] is True
    assert res["path"] is None
    assert res["snapshot_preview"] == '{"snapshot":{}}'
    assert [m for m, _ in sess.calls] == [
        "HeapProfiler.enable",
        "HeapProfiler.takeHeapSnapshot",
        "HeapProfiler.disable",
    ]
    assert len(sess.removed_listeners) == 1
    assert sess.detached is False
