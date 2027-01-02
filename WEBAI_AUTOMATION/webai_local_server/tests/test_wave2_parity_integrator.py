"""
TDVC integration suite for Wave 2 Playwright MCP & Chrome DevTools parity:
- ``ai._dispatch_command`` lazy-imported handlers (camelCase + snake_case) for
  ``codegen_exporter``, ``perf_tracer``, and ``memory_debugger``
- Decision 45 privacy gates across perf tracing & heap debugging
- Opt-in default-OFF gate (``allow_memory_debug``) for heap usage & snapshots
- ``webai_mcp_server.py`` opt-in ``slim`` mode / ``WEBAI_MCP_SLIM`` / ``--slim``
  while keeping default full mode (3-tool orchestrator wrapper) untouched
- ``local_webai_server_guided.py`` Freeform ``ALLOWED_ACTIONS`` & ``exec_action``
  gating plus Guided Mode zero-LLM invariance.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional
from unittest.mock import patch

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CLIENT_ROOT = REPO_ROOT / "webai_playwright_python"
SERVER_ROOT = REPO_ROOT / "webai_local_server"
for p in (str(REPO_ROOT), str(CLIENT_ROOT), str(SERVER_ROOT), str(SERVER_ROOT / "webai_local_server")):
    if p not in sys.path:
        sys.path.insert(0, p)

from webai_playwright.ai import ClientError, _dispatch_command  # noqa: E402
from webai_local_server import local_webai_server_guided as brain_srv  # noqa: E402
import webai_mcp_server  # noqa: E402


class _FakeCDSSession:
    """Minimal mocked CDP session for Wave 2 dispatch & server tests."""

    def __init__(self) -> None:
        self.calls: List[str] = []
        self.listeners: Dict[str, List[Any]] = {}

    def on(self, event: str, cb: Any) -> None:
        self.listeners.setdefault(event, []).append(cb)

    def remove_listener(self, event: str, cb: Any) -> None:
        if event in self.listeners and cb in self.listeners[event]:
            self.listeners[event].remove(cb)

    async def send(self, method: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        self.calls.append(method)
        if method == "Performance.getMetrics":
            return {"metrics": [{"name": "Documents", "value": 2.0}]}
        if method == "Runtime.getHeapUsage":
            return {"usedSize": 2 * 1024 * 1024, "totalSize": 8 * 1024 * 1024}
        if method == "HeapProfiler.takeHeapSnapshot":
            for cb in list(self.listeners.get("HeapProfiler.addHeapSnapshotChunk", [])):
                cb({"chunk": '{"snapshot":{"meta":{}}}'})
            return {}
        return {}

    async def detach(self) -> None:
        return None


class _FakeContext:
    """Minimal mocked BrowserContext supporting CDP session creation."""

    def __init__(self) -> None:
        self.pages: List[Any] = []
        self.cdp = _FakeCDSSession()

    async def new_cdp_session(self, page: Any) -> _FakeCDSSession:
        return self.cdp


class _FakePage:
    """Minimal mocked Playwright Page for Wave 2 dispatch tests."""

    def __init__(self, context: Optional[_FakeContext] = None) -> None:
        self.context = context or _FakeContext()
        self.url = "https://example.test/wave2"

    async def evaluate(self, script: str, arg: Any = None) -> Any:
        return {
            "supported": True,
            "navigation": [
                {
                    "startTime": 0.0,
                    "responseStart": 120.0,
                    "domContentLoadedEventEnd": 300.0,
                    "loadEventEnd": 600.0,
                }
            ],
            "paint": [{"name": "first-contentful-paint", "startTime": 200.0}],
            "largest_contentful_paint": [{"startTime": 420.0, "size": 2500}],
            "layout_shift": [{"value": 0.01, "hadRecentInput": False}],
            "resource_count": 2,
        }


class _FakeRunner:
    """Fake MCP runner recording submitted tasks for slim-mode verification."""

    def __init__(self) -> None:
        self.calls: List[Dict[str, Any]] = []

    async def submit_task(
        self,
        *,
        task_id: str,
        task: str,
        url: str,
        aria_snapshot_mode: bool,
        session_id: Optional[str],
    ) -> Dict[str, Any]:
        self.calls.append(
            {
                "task_id": task_id,
                "task": task,
                "url": url,
                "aria_snapshot_mode": aria_snapshot_mode,
                "session_id": session_id,
            }
        )
        return {
            "run_id": 77,
            "status": "success",
            "result": f"ran:{task}",
            "extracted_data": None,
            "artifact_paths": [],
        }


# ---------------------------------------------------------------------------
# 1. ai._dispatch_command Wave 2 Aliases & Privacy/Security Gates
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("cmd_name", ["exportCodegen", "export_codegen"])
def test_dispatch_export_codegen_aliases(cmd_name: str, tmp_path: Path) -> None:
    """exportCodegen / export_codegen dispatch converts steps cleanly and respects path containment."""
    page = _FakePage()
    out_file = tmp_path / "test_flow.ts"
    res = asyncio.run(
        _dispatch_command(
            page,
            {
                "name": cmd_name,
                "arguments": {
                    "steps": [
                        {"action": "open", "url": "https://example.test/login"},
                        {
                            "action": "click",
                            "locators": [
                                {"type": "xpath", "value": "//button"},
                                {"type": "test-id", "value": "login-btn"},
                            ],
                        },
                    ],
                    "lang": "typescript",
                    "testName": "test_login",
                    "outputPath": str(out_file),
                    "allowedRoots": [str(tmp_path)],
                },
            },
        )
    )
    assert res["ok"] is True
    assert res["lang"] == "typescript"
    assert "getByTestId" in res["code"]
    assert out_file.exists()


@pytest.mark.parametrize(
    "start_cmd,stop_cmd,analyze_cmd",
    [
        ("startPerfTrace", "stopPerfTrace", "analyzePerfInsights"),
        ("start_perf_trace", "stop_perf_trace", "analyze_perf_insights"),
    ],
)
def test_dispatch_perf_tracer_aliases_and_privacy(
    start_cmd: str,
    stop_cmd: str,
    analyze_cmd: str,
    tmp_path: Path,
) -> None:
    """Perf trace camelCase/snake_case aliases succeed normally and fail closed when private."""
    page = _FakePage()
    trace_file = tmp_path / "trace.json"

    s_res = asyncio.run(_dispatch_command(page, {"name": start_cmd, "arguments": {}}))
    assert s_res["ok"] is True and s_res["cdp_enabled"] is True

    i_res = asyncio.run(_dispatch_command(page, {"name": analyze_cmd, "arguments": {}}))
    assert i_res["ok"] is True
    assert i_res["vitals"]["ttfb_ms"] == 120.0

    st_res = asyncio.run(
        _dispatch_command(
            page,
            {
                "name": stop_cmd,
                "arguments": {"outputPath": str(trace_file), "allowedRoots": [str(tmp_path)]},
            },
        )
    )
    assert st_res["ok"] is True
    assert trace_file.exists()

    # Decision 45 privacy gate via page._webai_private_task
    page._webai_private_task = True
    for blocked_cmd in (start_cmd, stop_cmd, analyze_cmd):
        blocked = asyncio.run(_dispatch_command(page, {"name": blocked_cmd, "arguments": {}}))
        assert blocked["ok"] is False
        assert blocked.get("privacy_blocked") is True


@pytest.mark.parametrize(
    "usage_cmd,snap_cmd",
    [
        ("getHeapUsage", "takeHeapSnapshot"),
        ("get_heap_usage", "take_heap_snapshot"),
    ],
)
def test_dispatch_memory_debugger_gates_and_happy_path(
    usage_cmd: str,
    snap_cmd: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Heap commands default OFF, respect Decision 45 privacy, and succeed when explicitly opted in."""
    monkeypatch.delenv("WEBAI_ALLOW_MEMORY_DEBUG", raising=False)
    page = _FakePage()

    # Default OFF
    u_off = asyncio.run(_dispatch_command(page, {"name": usage_cmd, "arguments": {}}))
    s_off = asyncio.run(_dispatch_command(page, {"name": snap_cmd, "arguments": {}}))
    assert u_off["ok"] is False and "allow_memory_debug" in u_off["error"]
    assert s_off["ok"] is False and "allow_memory_debug" in s_off["error"]

    # Explicit opt-in works
    snap_file = tmp_path / "heap.heapsnapshot"
    u_on = asyncio.run(
        _dispatch_command(page, {"name": usage_cmd, "arguments": {"allowMemoryDebug": True}})
    )
    s_on = asyncio.run(
        _dispatch_command(
            page,
            {
                "name": snap_cmd,
                "arguments": {
                    "allow_memory_debug": True,
                    "outputPath": str(snap_file),
                    "allowedRoots": [str(tmp_path)],
                },
            },
        )
    )
    assert u_on["ok"] is True and u_on["usedSize"] == 2 * 1024 * 1024
    assert s_on["ok"] is True and snap_file.exists()

    # Decision 45 privacy beats explicit allow_memory_debug=True
    page._webai_private_task = True
    u_priv = asyncio.run(
        _dispatch_command(page, {"name": usage_cmd, "arguments": {"allowMemoryDebug": True}})
    )
    s_priv = asyncio.run(
        _dispatch_command(page, {"name": snap_cmd, "arguments": {"allowMemoryDebug": True}})
    )
    assert u_priv["ok"] is False and u_priv.get("privacy_blocked") is True
    assert s_priv["ok"] is False and s_priv.get("privacy_blocked") is True


def test_browser_run_code_unsafe_remains_excluded() -> None:
    """browser_run_code_unsafe / runCode remains permanently absent from dispatch and prompt."""
    page = _FakePage()
    with pytest.raises(ClientError):
        asyncio.run(_dispatch_command(page, {"name": "browser_run_code_unsafe", "arguments": {}}))
    with pytest.raises(ClientError):
        asyncio.run(_dispatch_command(page, {"name": "runCode", "arguments": {}}))
    assert "browser_run_code_unsafe" not in brain_srv.ALLOWED_ACTIONS
    assert "runCode" not in brain_srv.ALLOWED_ACTIONS


# ---------------------------------------------------------------------------
# 2. webai_mcp_server.py --slim / WEBAI_MCP_SLIM Mode
# ---------------------------------------------------------------------------


def test_mcp_server_slim_mode_and_default_preservation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """slim=False default keeps legacy 3-tool surface; slim=True / WEBAI_MCP_SLIM selects 3 slim tools."""
    monkeypatch.delenv("WEBAI_MCP_SLIM", raising=False)
    runner = _FakeRunner()
    gateway = webai_mcp_server.WebAIMCPGateway(runner=runner, artifacts_root=tmp_path)

    default_srv = webai_mcp_server.create_mcp_server(gateway=gateway)
    assert {t["name"] for t in default_srv.list_tools()} == {
        "run_webai_task",
        "get_task_status",
        "list_task_artifacts",
    }

    slim_srv = webai_mcp_server.create_mcp_server(gateway=gateway, slim=True)
    slim_tools = slim_srv.list_tools()
    assert [t["name"] for t in slim_tools] == ["navigate", "act", "snapshot"]

    nav_res = asyncio.run(slim_srv.call_tool("navigate", {"url": "https://example.test/slim"}))
    act_res = asyncio.run(slim_srv.call_tool("act", {"action": "click", "target": "Submit"}))
    snap_res = asyncio.run(slim_srv.call_tool("snapshot", {"mode": "aria", "search": "Submit"}))
    assert nav_res["status"] == "success"
    assert act_res["status"] == "success"
    assert snap_res["status"] == "success"
    assert len(runner.calls) == 3

    # Env opt-in
    monkeypatch.setenv("WEBAI_MCP_SLIM", "true")
    assert webai_mcp_server.resolve_slim_mode() is True
    assert webai_mcp_server.resolve_slim_mode(False) is False
    env_srv = webai_mcp_server.create_mcp_server(gateway=gateway)
    assert [t["name"] for t in env_srv.list_tools()] == ["navigate", "act", "snapshot"]


# ---------------------------------------------------------------------------
# 3. Server Freeform Wiring, Memory/Privacy Gates & Guided Mode Invariance
# ---------------------------------------------------------------------------


class _MockBrainWS:
    """In-memory WebSocket simulating client responses for handle_client tests."""

    def __init__(self, task_start: Dict[str, Any]) -> None:
        self._incoming: List[str] = [json.dumps(task_start)]
        self.sent: List[Dict[str, Any]] = []
        self.commands_dispatched: List[Dict[str, Any]] = []

    async def recv(self) -> str:
        if self._incoming:
            return self._incoming.pop(0)
        raise RuntimeError("No more incoming messages")

    async def send(self, raw: str) -> None:
        msg = json.loads(raw)
        self.sent.append(msg)
        if msg.get("type") == "command-request":
            cmd_name = msg.get("name")
            self.commands_dispatched.append(msg)
            result: Any = None
            if cmd_name == "getCurrentUrl":
                result = "https://example.test/app"
            elif cmd_name == "getTitle":
                result = "Example"
            elif cmd_name == "getInteractiveElements":
                result = []
            elif cmd_name == "tabList":
                result = {"count": 1, "active_index": 0, "tabs": []}
            elif cmd_name == "getAriaSnapshot":
                result = '- button "Save"'
            elif cmd_name in ("getHeapUsage", "takeHeapSnapshot", "startPerfTrace", "analyzePerfInsights", "exportCodegen"):
                result = {"ok": True, "cmd": cmd_name}
            self._incoming.append(
                json.dumps(
                    {
                        "type": "command-response",
                        "taskId": msg.get("taskId"),
                        "index": msg.get("index"),
                        "result": json.dumps(result),
                    }
                )
            )


def test_server_freeform_wave2_gates_and_dispatch(monkeypatch: pytest.MonkeyPatch) -> None:
    """Freeform gates heap commands by default, blocks perf/heap in private_task, and allows opt-in."""
    monkeypatch.delenv("WEBAI_ALLOW_MEMORY_DEBUG", raising=False)
    monkeypatch.setenv("TASK_NORMALIZATION", "0")

    # 1. Default OFF blocks getHeapUsage even if LLM passes allow_memory_debug=True
    ws_blocked = _MockBrainWS(
        {
            "type": "task-start",
            "taskId": "w2_mem_gate",
            "task": "Inspect page heap usage",
            "options": {"aria_snapshot_mode": True},
            "snapshot": {"dom": "", "screenshot": None},
        }
    )
    prompts_1: List[str] = []

    async def _llm_mem_blocked(sys_p: str, usr_p: str, **kw: Any) -> str:
        prompts_1.append(usr_p)
        if len(prompts_1) == 1:
            return json.dumps([{"action": "getHeapUsage", "allow_memory_debug": True}])
        return json.dumps([{"action": "done", "summary": "Blocked cleanly"}])

    with patch.object(brain_srv, "fetch_runtime_settings", return_value={"max_llm_rounds": "3", "max_actions_per_round": "3"}), patch.object(
        brain_srv, "llm_plan_chat", side_effect=_llm_mem_blocked
    ):
        asyncio.run(brain_srv.handle_client(ws_blocked))

    assert not any(c["name"] == "getHeapUsage" for c in ws_blocked.commands_dispatched)
    assert any("allow_memory_debug" in p for p in prompts_1[1:])

    # 2. Private task blocks perf tracing & heap usage cleanly
    ws_priv = _MockBrainWS(
        {
            "type": "task-start",
            "taskId": "w2_priv_gate",
            "task": "Open account login and analyze performance",
            "options": {"aria_snapshot_mode": True, "private_task": True, "allow_memory_debug": True},
            "snapshot": {"dom": "", "screenshot": None},
        }
    )
    prompts_2: List[str] = []

    async def _llm_priv(sys_p: str, usr_p: str, **kw: Any) -> str:
        prompts_2.append(usr_p)
        if len(prompts_2) == 1:
            return json.dumps([{"action": "analyzePerfInsights"}, {"action": "getHeapUsage"}])
        return json.dumps([{"action": "done", "summary": "Privacy blocked"}])

    with patch.object(brain_srv, "fetch_runtime_settings", return_value={"max_llm_rounds": "3", "max_actions_per_round": "3"}), patch.object(
        brain_srv, "llm_plan_chat", side_effect=_llm_priv
    ):
        asyncio.run(brain_srv.handle_client(ws_priv))

    assert not any(c["name"] in ("analyzePerfInsights", "getHeapUsage") for c in ws_priv.commands_dispatched)
    assert any("Decision 45" in p or "private" in p.lower() for p in prompts_2[1:])

    # 3. Opted-in non-private dispatches analyzePerfInsights, getHeapUsage, exportCodegen
    ws_ok = _MockBrainWS(
        {
            "type": "task-start",
            "taskId": "w2_ok",
            "task": "Analyze perf, check heap, and export codegen",
            "options": {"aria_snapshot_mode": True, "allow_memory_debug": True},
            "snapshot": {"dom": "", "screenshot": None},
        }
    )
    round_count = 0

    async def _llm_ok(sys_p: str, usr_p: str, **kw: Any) -> str:
        nonlocal round_count
        round_count += 1
        if round_count == 1:
            return json.dumps(
                [
                    {"action": "analyzePerfInsights"},
                    {"action": "getHeapUsage"},
                    {"action": "exportCodegen", "steps": [{"action": "open", "url": "https://example.test"}], "lang": "python"},
                ]
            )
        return json.dumps([{"action": "done", "summary": "All Wave 2 actions ran"}])

    with patch.object(brain_srv, "fetch_runtime_settings", return_value={"max_llm_rounds": "3", "max_actions_per_round": "4"}), patch.object(
        brain_srv, "llm_plan_chat", side_effect=_llm_ok
    ):
        asyncio.run(brain_srv.handle_client(ws_ok))

    dispatched = [c["name"] for c in ws_ok.commands_dispatched]
    assert "analyzePerfInsights" in dispatched
    assert "getHeapUsage" in dispatched
    assert "exportCodegen" in dispatched
    heap_cmd = next(c for c in ws_ok.commands_dispatched if c["name"] == "getHeapUsage")
    assert heap_cmd["arguments"].get("allowMemoryDebug") is True


def test_guided_mode_zero_llm_invariant_preserved(monkeypatch: pytest.MonkeyPatch) -> None:
    """Guided mode continues running recorded_steps deterministically with zero LLM calls."""
    monkeypatch.setenv("TASK_NORMALIZATION", "0")
    ws = _MockBrainWS(
        {
            "type": "task-start",
            "taskId": "w2_guided",
            "task": "Run guided flow",
            "options": {
                "recorded_steps": [
                    {"action": "open", "url": "https://example.test/form"},
                    {"action": "click", "name": "Save", "locators": [{"type": "test-id", "value": "save-btn"}]},
                ]
            },
            "snapshot": {"dom": "", "screenshot": None},
        }
    )

    def _forbid_llm(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("Guided mode must never invoke llm_plan_chat")

    with patch.object(brain_srv, "fetch_runtime_settings", return_value={}), patch.object(
        brain_srv, "llm_plan_chat", side_effect=_forbid_llm
    ):
        asyncio.run(brain_srv.handle_client(ws))

    assert any(m.get("type") == "task-complete" and m.get("success") is True for m in ws.sent)
    assert any(c["name"] == "clickWithFallback" for c in ws.commands_dispatched)
