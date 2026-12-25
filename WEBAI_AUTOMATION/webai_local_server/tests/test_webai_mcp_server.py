"""
TDVC suite for the isolated, multi-user-safe WebAI MCP Gateway (`webai_mcp_server.py`).
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


class _ConcurrentFakeRunner:
    """Thread/async-safe fake runner verifying isolated task execution and semaphore concurrency."""

    def __init__(self, delay_sec: float = 0.04, artifacts_root: Optional[Path] = None) -> None:
        self.delay_sec = delay_sec
        self.artifacts_root = artifacts_root
        self.active_count = 0
        self.max_observed_active = 0
        self._counter = 100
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
        self.active_count += 1
        if self.active_count > self.max_observed_active:
            self.max_observed_active = self.active_count
        try:
            self._counter += 1
            run_id = self._counter
            self.calls.append(
                {
                    "task_id": task_id,
                    "run_id": run_id,
                    "task": task,
                    "url": url,
                    "aria_snapshot_mode": aria_snapshot_mode,
                    "session_id": session_id,
                }
            )
            await asyncio.sleep(self.delay_sec)

            artifact_paths: List[Any] = []
            if self.artifacts_root is not None:
                task_dir = self.artifacts_root / task_id
                task_dir.mkdir(parents=True, exist_ok=True)
                out_file = task_dir / f"run_{run_id}_export.json"
                out_file.write_text(json.dumps({"task_id": task_id, "task": task}), encoding="utf-8")
                artifact_paths.append(
                    {
                        "filename": out_file.name,
                        "path": str(out_file),
                        "content_type": "application/json",
                        "size_bytes": out_file.stat().st_size,
                    }
                )
                # Inject a malicious sibling/traversal artifact candidate that the gateway MUST strip out
                artifact_paths.append(
                    {
                        "filename": "secret.txt",
                        "path": str(self.artifacts_root / "other_task" / "secret.txt"),
                    }
                )

            return {
                "run_id": run_id,
                "status": "success",
                "result": f"Result for {task} ({session_id or 'anon'})",
                "extracted_data": {"marker": task, "session_id": session_id},
                "artifact_paths": artifact_paths,
            }
        finally:
            self.active_count -= 1


@pytest.mark.asyncio
async def test_concurrent_run_webai_task_isolation_and_semaphore_cap(tmp_path: Path) -> None:
    """10 concurrent tasks receive unique IDs, isolated outputs, and stay within asyncio.Semaphore cap."""
    from webai_mcp_server import WebAIMCPGateway

    runner = _ConcurrentFakeRunner(delay_sec=0.05, artifacts_root=tmp_path)
    gateway = WebAIMCPGateway(max_concurrency=3, runner=runner, artifacts_root=tmp_path)

    coros = [
        gateway.run_webai_task(
            task=f"Extract pricing tier {i}",
            url=f"https://example.com/tier/{i}",
            aria_snapshot_mode=(i % 2 == 0),
            session_id=f"user_sess_{i}",
        )
        for i in range(10)
    ]
    results = await asyncio.gather(*coros)

    assert len(results) == 10
    assert runner.max_observed_active <= 3
    assert runner.max_observed_active >= 2

    task_ids = [r["task_id"] for r in results]
    run_ids = [r["run_id"] for r in results]
    assert len(set(task_ids)) == 10
    assert len(set(run_ids)) == 10

    for idx, res in enumerate(results):
        assert res["status"] == "success"
        assert res["extracted_data"] == {"marker": f"Extract pricing tier {idx}", "session_id": f"user_sess_{idx}"}
        assert f"Extract pricing tier {idx}" in res["result"]
        # Sibling/outside artifact MUST be filtered out by per-task path validation
        assert len(res["artifact_paths"]) == 1
        assert res["task_id"] in res["artifact_paths"][0]["path"]


@pytest.mark.parametrize(
    "bad_id",
    [
        "../secret",
        "..\\secret",
        "foo/bar",
        "foo\\bar",
        ".hidden",
        "bad\x00id",
        "",
        "   ",
        "id with spaces",
        "a" * 200,
    ],
)
@pytest.mark.asyncio
async def test_rejects_path_traversal_and_invalid_ids(bad_id: str, tmp_path: Path) -> None:
    """Path traversal or malformed task_id/session_id is rejected across run, status, and artifacts."""
    from webai_mcp_server import WebAIMCPGateway

    runner = _ConcurrentFakeRunner(delay_sec=0.01, artifacts_root=tmp_path)
    gateway = WebAIMCPGateway(max_concurrency=2, runner=runner, artifacts_root=tmp_path)

    run_err = await gateway.run_webai_task(task="Open dashboard", session_id=bad_id)
    assert run_err["status"] == "error"
    assert "session_id" in run_err["error"].lower()
    assert runner.calls == []

    status_err = await gateway.get_task_status(task_id=bad_id)
    assert status_err["status"] == "error"
    assert status_err.get("result") is None

    artifacts_err = await gateway.list_task_artifacts(task_id=bad_id)
    assert artifacts_err["status"] == "error"
    assert artifacts_err["artifacts"] == []


@pytest.mark.asyncio
async def test_rejects_empty_or_invalid_task_and_url(tmp_path: Path) -> None:
    """Empty, over-length, or non-http URL inputs return structured errors without dispatching."""
    from webai_mcp_server import WebAIMCPGateway

    runner = _ConcurrentFakeRunner(delay_sec=0.01, artifacts_root=tmp_path)
    gateway = WebAIMCPGateway(runner=runner, artifacts_root=tmp_path)

    empty_task = await gateway.run_webai_task(task="   ")
    assert empty_task["status"] == "error"

    bad_url = await gateway.run_webai_task(task="Check page", url="file:///etc/passwd")
    assert bad_url["status"] == "error"
    assert runner.calls == []


@pytest.mark.asyncio
async def test_get_task_status_and_list_task_artifacts_are_strictly_scoped(tmp_path: Path) -> None:
    """Status and artifact listings stay strictly scoped to the requested task_id with no cross-talk."""
    from webai_mcp_server import WebAIMCPGateway

    runner = _ConcurrentFakeRunner(delay_sec=0.01, artifacts_root=tmp_path)
    gateway = WebAIMCPGateway(runner=runner, artifacts_root=tmp_path)

    r1 = await gateway.run_webai_task(task="Alpha job", session_id="alice")
    r2 = await gateway.run_webai_task(task="Beta job", session_id="bob")

    s1 = await gateway.get_task_status(r1["task_id"])
    s2 = await gateway.get_task_status(r2["task_id"])
    assert s1["task_id"] == r1["task_id"]
    assert s1["run_id"] == r1["run_id"]
    assert "Alpha job" in s1["summary"]
    assert "Beta job" not in s1["summary"]
    assert s2["task_id"] == r2["task_id"]
    assert "Beta job" in s2["summary"]

    a1 = await gateway.list_task_artifacts(r1["task_id"])
    a2 = await gateway.list_task_artifacts(r2["task_id"])
    assert a1["status"] == "success"
    assert len(a1["artifacts"]) == 1
    assert a1["artifacts"][0]["filename"] == f"run_{r1['run_id']}_export.json"
    assert len(a2["artifacts"]) == 1
    assert a2["artifacts"][0]["filename"] == f"run_{r2['run_id']}_export.json"

    missing = await gateway.get_task_status("task_does_not_exist")
    assert missing["status"] == "not_found"


@pytest.mark.asyncio
async def test_orchestrator_offline_and_timeout_degrade_cleanly(tmp_path: Path) -> None:
    """HTTP ConnectError and ReadTimeout degrade to structured MCP error payloads instead of crashing."""
    from webai_mcp_server import HttpOrchestratorRunner, WebAIMCPGateway

    def _failing_handler(request: httpx.Request) -> httpx.Response:
        if "timeout" in request.content.decode("utf-8", errors="ignore"):
            raise httpx.ReadTimeout("Orchestrator timed out", request=request)
        raise httpx.ConnectError("Connection refused", request=request)

    transport = httpx.MockTransport(_failing_handler)
    http_runner = HttpOrchestratorRunner(
        base_url="http://localhost:8000",
        transport=transport,
    )
    gateway = WebAIMCPGateway(runner=http_runner, artifacts_root=tmp_path)

    offline_res = await gateway.run_webai_task(task="Open dashboard")
    assert offline_res["status"] == "error"
    assert "ConnectError" in offline_res["error"] or "Connection refused" in offline_res["error"]
    assert offline_res["task_id"].startswith("task_")

    timeout_res = await gateway.run_webai_task(task="Trigger timeout test")
    assert timeout_res["status"] == "error"
    assert "ReadTimeout" in timeout_res["error"] or "timed out" in timeout_res["error"]

    # Stored error state should be inspectable via get_task_status without crashing
    st = await gateway.get_task_status(timeout_res["task_id"])
    assert st["status"] == "error"
    assert st["task_id"] == timeout_res["task_id"]


@pytest.mark.asyncio
async def test_mcp_tool_schemas_and_fallback_wrapper(tmp_path: Path) -> None:
    """Fallback MCP gateway wrapper exposes strict JSON schemas and invokes all 3 tools cleanly."""
    from webai_mcp_server import TOOL_SCHEMAS, WebAIMCPGateway, create_mcp_server

    assert set(TOOL_SCHEMAS.keys()) == {"run_webai_task", "get_task_status", "list_task_artifacts"}
    for name, schema in TOOL_SCHEMAS.items():
        assert schema["type"] == "object", f"{name} schema must be object"
        assert "properties" in schema
        assert schema.get("additionalProperties") is False

    runner = _ConcurrentFakeRunner(delay_sec=0.01, artifacts_root=tmp_path)
    gateway = WebAIMCPGateway(runner=runner, artifacts_root=tmp_path)
    server = create_mcp_server(gateway=gateway)

    tools = server.list_tools()
    assert {t["name"] for t in tools} == {"run_webai_task", "get_task_status", "list_task_artifacts"}

    run_out = await server.call_tool("run_webai_task", {"task": "Inspect catalog"})
    assert run_out["status"] == "success"
    st_out = await server.call_tool("get_task_status", {"task_id": run_out["task_id"]})
    assert st_out["status"] == "success"
    art_out = await server.call_tool("list_task_artifacts", {"task_id": run_out["task_id"]})
    assert len(art_out["artifacts"]) == 1
