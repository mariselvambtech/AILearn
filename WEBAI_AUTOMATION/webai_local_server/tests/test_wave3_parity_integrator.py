"""
TDVC integration suite for Wave 3 Playwright MCP & Chrome DevTools parity:
- ``ai._dispatch_command`` lazy-imported handlers (camelCase + snake_case) for
  ``trace_inspector`` (``inspectTraceZip``, ``recordVideoChapter``),
  ``heap_analyzer`` (``summarizeHeapSnapshot``, ``diffHeapSnapshots``), and
  ``lighthouse_audit`` (``runLighthouseAudit``)
- Decision 45 privacy gates (``private_task=True`` fails closed across trace
  inspection, heap analysis, and Lighthouse audits — both in ``ai.py`` and
  in ``local_webai_server_guided.py`` Freeform ``exec_action``)
- ``local_webai_server_guided.py`` ``ALLOWED_ACTIONS`` exemplars (39-41) and
  Guided Mode zero-LLM invariance.
"""
from __future__ import annotations

import asyncio
import json
import sys
import zipfile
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
from webai_playwright import lighthouse_audit as lh_mod  # noqa: E402
from webai_playwright import trace_inspector  # noqa: E402
from webai_local_server import local_webai_server_guided as brain_srv  # noqa: E402


class _FakeContext:
    """Minimal mocked BrowserContext with optional privacy marker."""

    def __init__(self, private_task: bool = False) -> None:
        self.pages: List[Any] = []
        if private_task:
            self._webai_private_task = True


class _FakePage:
    """Minimal mocked Playwright Page for Wave 3 dispatch tests."""

    def __init__(
        self,
        *,
        url: str = "https://example.test/wave3",
        private_task: bool = False,
        context_private: bool = False,
    ) -> None:
        self.context = _FakeContext(private_task=context_private)
        self.url = url
        if private_task:
            self._webai_private_task = True


def _build_trace_zip(dest: Path) -> Path:
    """Create a valid minimal Playwright trace.zip archive for testing."""
    lines = [
        json.dumps(
            {
                "type": "before",
                "callId": "call-1",
                "apiName": "page.click",
                "params": {"selector": "#submit"},
                "startTime": 100.0,
            }
        ),
        json.dumps(
            {
                "type": "after",
                "callId": "call-1",
                "endTime": 145.0,
            }
        ),
        json.dumps(
            {
                "type": "console",
                "messageType": "error",
                "text": "Simulated console error",
                "time": 120.0,
            }
        ),
        json.dumps(
            {
                "type": "resource-snapshot",
                "snapshot": {
                    "request": {"method": "GET", "url": "https://example.test/api"},
                    "response": {"status": 500},
                    "time": 25.0,
                },
            }
        ),
    ]
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("trace.trace", "\n".join(lines) + "\n")
    return dest


def _build_heapsnapshot(
    *,
    array_count: int = 1,
    array_self_size: int = 128,
    leaked_count: int = 0,
    leaked_size_each: int = 1024,
) -> Dict[str, Any]:
    """Build a minimal valid V8 .heapsnapshot dict with 5 node fields and 3 edge fields."""
    node_fields = ["type", "name", "id", "self_size", "edge_count"]
    type_enum = ["hidden", "array", "string", "object", "code", "closure"]
    strings = ["", "Array", "Window", "LeakedCacheEntry"]

    nodes: List[int] = []
    next_id = 1
    for _ in range(array_count):
        nodes.extend([1, 1, next_id, array_self_size, 0])  # type=1(array), name=1("Array")
        next_id += 1
    for _ in range(leaked_count):
        nodes.extend([3, 3, next_id, leaked_size_each, 0])  # type=3(object), name=3("LeakedCacheEntry")
        next_id += 1

    return {
        "snapshot": {
            "meta": {
                "node_fields": node_fields,
                "node_types": [type_enum, "string", "number", "number", "number"],
                "edge_fields": ["type", "name_or_index", "to_node"],
                "edge_types": [["context", "element", "property"], "string_or_number", "node"],
            },
            "node_count": len(nodes) // 5,
            "edge_count": 0,
        },
        "nodes": nodes,
        "edges": [],
        "strings": strings,
    }


class _FakeSubprocess:
    """Mock async subprocess returning Lighthouse CLI JSON."""

    def __init__(self, stdout_data: bytes, returncode: int = 0) -> None:
        self._stdout = stdout_data
        self.returncode = returncode

    async def communicate(self) -> tuple[bytes, bytes]:
        return self._stdout, b""

    def kill(self) -> None:
        self.returncode = -9

    async def wait(self) -> int:
        return self.returncode


# ---------------------------------------------------------------------------
# 1. ai._dispatch_command Wave 3 Aliases & Decision 45 Privacy Gates
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("cmd_name", ["inspectTraceZip", "inspect_trace_zip"])
def test_dispatch_inspect_trace_zip_aliases_and_privacy(cmd_name: str, tmp_path: Path) -> None:
    """inspectTraceZip / inspect_trace_zip dispatches cleanly and blocks on private_task."""
    trace_zip = _build_trace_zip(tmp_path / "run.zip")
    page = _FakePage()

    res = asyncio.run(
        _dispatch_command(
            page,
            {
                "name": cmd_name,
                "arguments": {
                    "tracePath": str(trace_zip),
                    "allowedRoots": [str(tmp_path)],
                    "limit": 20,
                },
            },
        )
    )
    assert res["ok"] is True
    assert res["summary"]["total_actions"] >= 1
    assert res["summary"]["total_errors"] >= 1
    assert res["summary"]["failed_network"] >= 1

    # Argument-level private_task block
    priv_arg = asyncio.run(
        _dispatch_command(
            page,
            {
                "name": cmd_name,
                "arguments": {
                    "tracePath": str(trace_zip),
                    "allowedRoots": [str(tmp_path)],
                    "private_task": True,
                },
            },
        )
    )
    assert priv_arg["ok"] is False and priv_arg.get("privacy_blocked") is True

    # Page-level private flag block
    priv_page = _FakePage(private_task=True)
    priv_res = asyncio.run(
        _dispatch_command(
            priv_page,
            {
                "name": cmd_name,
                "arguments": {"tracePath": str(trace_zip), "allowedRoots": [str(tmp_path)]},
            },
        )
    )
    assert priv_res["ok"] is False and priv_res.get("privacy_blocked") is True


@pytest.mark.parametrize("cmd_name", ["recordVideoChapter", "record_video_chapter"])
def test_dispatch_record_video_chapter_aliases(cmd_name: str) -> None:
    """recordVideoChapter / record_video_chapter stores structured markers on active_page."""
    page = _FakePage()
    res1 = asyncio.run(
        _dispatch_command(
            page,
            {
                "name": cmd_name,
                "arguments": {
                    "title": "Checkout Started",
                    "timestampMs": 1250.5,
                    "category": "milestone",
                    "metadata": {"step": 2},
                },
            },
        )
    )
    assert res1["ok"] is True
    assert res1["count"] == 1
    assert res1["chapter"]["title"] == "Checkout Started"
    assert res1["chapter"]["timestamp_ms"] == 1250.5

    chapters = trace_inspector.get_video_chapters(page)
    assert len(chapters) == 1
    assert chapters[0]["category"] == "milestone"
    assert chapters[0]["metadata"] == {"step": 2}

    bad = asyncio.run(_dispatch_command(page, {"name": cmd_name, "arguments": {"title": "   "}}))
    assert bad["ok"] is False


@pytest.mark.parametrize("cmd_name", ["summarizeHeapSnapshot", "summarize_heap_snapshot"])
def test_dispatch_summarize_heap_snapshot_aliases_and_privacy(cmd_name: str, tmp_path: Path) -> None:
    """summarizeHeapSnapshot / summarize_heap_snapshot parses files/dicts and enforces Decision 45."""
    snap_path = tmp_path / "before.heapsnapshot"
    snap_dict = _build_heapsnapshot(array_count=2, array_self_size=256, leaked_count=1, leaked_size_each=512)
    snap_path.write_text(json.dumps(snap_dict), encoding="utf-8")

    page = _FakePage()
    res_file = asyncio.run(
        _dispatch_command(
            page,
            {
                "name": cmd_name,
                "arguments": {
                    "path": str(snap_path),
                    "topN": 5,
                    "allowedRoots": [str(tmp_path)],
                },
            },
        )
    )
    assert res_file["ok"] is True
    assert res_file["node_count"] == 3
    assert res_file["total_self_size"] == 1024

    res_inline = asyncio.run(
        _dispatch_command(
            page,
            {
                "name": cmd_name,
                "arguments": {"snapshot": snap_dict, "top_n": 3},
            },
        )
    )
    assert res_inline["ok"] is True
    assert res_inline["total_self_size"] == 1024

    priv_ctx_page = _FakePage(context_private=True)
    blocked = asyncio.run(
        _dispatch_command(
            priv_ctx_page,
            {
                "name": cmd_name,
                "arguments": {"path": str(snap_path), "allowedRoots": [str(tmp_path)]},
            },
        )
    )
    assert blocked["ok"] is False and blocked.get("privacy_blocked") is True


@pytest.mark.parametrize("cmd_name", ["diffHeapSnapshots", "diff_heap_snapshots"])
def test_dispatch_diff_heap_snapshots_aliases_and_privacy(cmd_name: str, tmp_path: Path) -> None:
    """diffHeapSnapshots / diff_heap_snapshots flags growing objects and blocks private tasks."""
    before_path = tmp_path / "before.heapsnapshot"
    after_path = tmp_path / "after.heapsnapshot"
    before_path.write_text(json.dumps(_build_heapsnapshot(array_count=1, leaked_count=1, leaked_size_each=256)), encoding="utf-8")
    after_path.write_text(json.dumps(_build_heapsnapshot(array_count=1, leaked_count=4, leaked_size_each=512)), encoding="utf-8")

    page = _FakePage()
    diff_res = asyncio.run(
        _dispatch_command(
            page,
            {
                "name": cmd_name,
                "arguments": {
                    "beforePath": str(before_path),
                    "afterPath": str(after_path),
                    "allowedRoots": [str(tmp_path)],
                    "topN": 5,
                },
            },
        )
    )
    assert diff_res["ok"] is True
    assert diff_res["delta_bytes"] == (4 * 512) - 256
    assert any(item["name"] == "LeakedCacheEntry" for item in diff_res["likely_leaks"])

    priv_page = _FakePage(private_task=True)
    blocked = asyncio.run(
        _dispatch_command(
            priv_page,
            {
                "name": cmd_name,
                "arguments": {
                    "before": str(before_path),
                    "after": str(after_path),
                    "allowedRoots": [str(tmp_path)],
                },
            },
        )
    )
    assert blocked["ok"] is False and blocked.get("privacy_blocked") is True


@pytest.mark.parametrize("cmd_name", ["runLighthouseAudit", "run_lighthouse_audit"])
def test_dispatch_run_lighthouse_audit_aliases_and_privacy(
    cmd_name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """runLighthouseAudit degrades gracefully when CLI absent, parses scores, and enforces Decision 45."""
    page = _FakePage(url="https://example.test/landing")

    # 1. Missing CLI degrades cleanly with available=False
    monkeypatch.setattr(lh_mod.shutil, "which", lambda _name: None)
    missing_res = asyncio.run(_dispatch_command(page, {"name": cmd_name, "arguments": {}}))
    assert missing_res["ok"] is False
    assert missing_res["available"] is False

    # 2. Available mocked CLI parses normalized scores & failing audits
    monkeypatch.setattr(lh_mod.shutil, "which", lambda _name: "/usr/local/bin/lighthouse")
    sample_lhr = json.dumps(
        {
            "finalDisplayedUrl": "https://example.test/landing",
            "categories": {
                "performance": {"score": 0.88},
                "accessibility": {"score": 0.96},
            },
            "audits": {
                "largest-contentful-paint": {
                    "title": "Largest Contentful Paint",
                    "score": 0.45,
                    "displayValue": "3.8 s",
                    "scoreDisplayMode": "numeric",
                }
            },
        }
    ).encode("utf-8")

    async def _fake_exec(*args: Any, **kwargs: Any) -> _FakeSubprocess:
        return _FakeSubprocess(sample_lhr, returncode=0)

    monkeypatch.setattr(lh_mod.asyncio, "create_subprocess_exec", _fake_exec)
    ok_res = asyncio.run(
        _dispatch_command(
            page,
            {
                "name": cmd_name,
                "arguments": {"categories": ["performance", "accessibility"], "timeoutSec": 15},
            },
        )
    )
    assert ok_res["ok"] is True
    assert ok_res["available"] is True
    assert ok_res["scores"] == {"performance": 88, "accessibility": 96}
    assert ok_res["failing_audits"][0]["id"] == "largest-contentful-paint"

    # 3. Private task blocks without running subprocess
    priv_page = _FakePage(private_task=True)
    blocked = asyncio.run(_dispatch_command(priv_page, {"name": cmd_name, "arguments": {"url": "https://example.test"}}))
    assert blocked["ok"] is False and blocked.get("privacy_blocked") is True


def test_dispatch_still_rejects_unknown_command() -> None:
    """Unknown Wave 3 command names must still raise ClientError."""
    page = _FakePage()
    with pytest.raises(ClientError, match="Unsupported command"):
        asyncio.run(_dispatch_command(page, {"name": "browser_run_code_unsafe", "arguments": {}}))


# ---------------------------------------------------------------------------
# 2. local_webai_server_guided.py Wave 3 Wiring, Privacy Gates & Guided Invariant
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
                result = '- button "Continue"'
            elif cmd_name in (
                "recordVideoChapter",
                "inspectTraceZip",
                "summarizeHeapSnapshot",
                "diffHeapSnapshots",
                "runLighthouseAudit",
            ):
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


def test_server_allowed_actions_include_wave3_exemplars() -> None:
    """ALLOWED_ACTIONS documents recordVideoChapter, summarizeHeapSnapshot, and runLighthouseAudit."""
    assert "recordVideoChapter" in brain_srv.ALLOWED_ACTIONS
    assert "inspectTraceZip" in brain_srv.ALLOWED_ACTIONS
    assert "summarizeHeapSnapshot" in brain_srv.ALLOWED_ACTIONS
    assert "diffHeapSnapshots" in brain_srv.ALLOWED_ACTIONS
    assert "runLighthouseAudit" in brain_srv.ALLOWED_ACTIONS


def test_server_freeform_wave3_privacy_gates_and_dispatch(monkeypatch: pytest.MonkeyPatch) -> None:
    """Freeform blocks inspectTraceZip/heap/lighthouse on private tasks and dispatches non-private calls."""
    monkeypatch.setenv("TASK_NORMALIZATION", "0")

    # 1. Decision 45 private_task blocks inspectTraceZip, summarizeHeapSnapshot, diffHeapSnapshots, runLighthouseAudit
    ws_priv = _MockBrainWS(
        {
            "type": "task-start",
            "taskId": "w3_priv_gate",
            "task": "Audit private dashboard",
            "options": {"aria_snapshot_mode": True, "private_task": True},
            "snapshot": {"dom": "", "screenshot": None},
        }
    )
    prompts_priv: List[str] = []

    async def _llm_priv(sys_p: str, usr_p: str, **kw: Any) -> str:
        prompts_priv.append(usr_p)
        if len(prompts_priv) == 1:
            return json.dumps(
                [
                    {"action": "inspectTraceZip", "trace_path": "trace.zip"},
                    {"action": "summarizeHeapSnapshot", "path": "before.heapsnapshot"},
                    {"action": "diffHeapSnapshots", "before": "a.heapsnapshot", "after": "b.heapsnapshot"},
                    {"action": "runLighthouseAudit", "url": "https://example.test/private"},
                ]
            )
        return json.dumps([{"action": "done", "summary": "All Wave 3 private gates enforced"}])

    with patch.object(
        brain_srv, "fetch_runtime_settings", return_value={"max_llm_rounds": "3", "max_actions_per_round": "5"}
    ), patch.object(brain_srv, "llm_plan_chat", side_effect=_llm_priv):
        asyncio.run(brain_srv.handle_client(ws_priv))

    dispatched_priv = [c["name"] for c in ws_priv.commands_dispatched]
    for blocked_cmd in ("inspectTraceZip", "summarizeHeapSnapshot", "diffHeapSnapshots", "runLighthouseAudit"):
        assert blocked_cmd not in dispatched_priv
    assert any("Decision 45" in p for p in prompts_priv[1:])

    # 2. Non-private task dispatches all five Wave 3 commands with clean camelCase payloads
    ws_ok = _MockBrainWS(
        {
            "type": "task-start",
            "taskId": "w3_ok",
            "task": "Mark chapter, inspect trace, diff heap, and run lighthouse",
            "options": {"aria_snapshot_mode": True},
            "snapshot": {"dom": "", "screenshot": None},
        }
    )
    round_num = 0

    async def _llm_ok(sys_p: str, usr_p: str, **kw: Any) -> str:
        nonlocal round_num
        round_num += 1
        if round_num == 1:
            return json.dumps(
                [
                    {"action": "recordVideoChapter", "title": "Start Audit", "category": "diag"},
                    {"action": "inspectTraceZip", "trace_path": "recordings/run.zip", "filter": "errors", "limit": 25},
                    {"action": "summarizeHeapSnapshot", "path": "recordings/s1.heapsnapshot", "top_n": 5},
                    {"action": "diffHeapSnapshots", "before": "recordings/s1.heapsnapshot", "after": "recordings/s2.heapsnapshot", "top_n": 5},
                    {"action": "runLighthouseAudit", "url": "https://example.test/app", "categories": ["performance", "seo"], "timeout_sec": 30},
                ]
            )
        return json.dumps([{"action": "done", "summary": "All Wave 3 actions ran"}])

    with patch.object(
        brain_srv, "fetch_runtime_settings", return_value={"max_llm_rounds": "3", "max_actions_per_round": "6"}
    ), patch.object(brain_srv, "llm_plan_chat", side_effect=_llm_ok):
        asyncio.run(brain_srv.handle_client(ws_ok))

    by_name = {c["name"]: c["arguments"] for c in ws_ok.commands_dispatched}
    assert by_name["recordVideoChapter"]["title"] == "Start Audit"
    assert by_name["recordVideoChapter"]["category"] == "diag"
    assert by_name["inspectTraceZip"]["tracePath"] == "recordings/run.zip"
    assert by_name["inspectTraceZip"]["filterType"] == "errors"
    assert by_name["inspectTraceZip"]["limit"] == 25
    assert by_name["summarizeHeapSnapshot"]["path"] == "recordings/s1.heapsnapshot"
    assert by_name["summarizeHeapSnapshot"]["topN"] == 5
    assert by_name["diffHeapSnapshots"]["before"] == "recordings/s1.heapsnapshot"
    assert by_name["diffHeapSnapshots"]["after"] == "recordings/s2.heapsnapshot"
    assert by_name["runLighthouseAudit"]["url"] == "https://example.test/app"
    assert by_name["runLighthouseAudit"]["categories"] == ["performance", "seo"]
    assert by_name["runLighthouseAudit"]["timeoutSec"] == 30


def test_wave3_guided_mode_zero_llm_invariant_preserved(monkeypatch: pytest.MonkeyPatch) -> None:
    """Guided mode remains 100% deterministic with zero LLM calls after Wave 3 wiring."""
    monkeypatch.setenv("TASK_NORMALIZATION", "0")
    ws = _MockBrainWS(
        {
            "type": "task-start",
            "taskId": "w3_guided",
            "task": "Run guided click",
            "options": {
                "recorded_steps": [
                    {"action": "open", "url": "https://example.test/checkout"},
                    {"action": "click", "name": "Pay", "locators": [{"type": "test-id", "value": "pay-btn"}]},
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
