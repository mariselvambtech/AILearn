"""
TDVC QA Suite for the Distributed Control Plane & Remote Worker Agent architecture.

Covers:
1. Worker authentication (WORKER_API_KEY + WEBAI_DEFAULT_API_KEY fallback),
   registration, 10s heartbeat telemetry, and GET /api/machines listing.
2. Targeted dispatch on POST /api/automations/autonomous and POST /api/automations/run:
   - Atomic online -> busy transition, URL sanitization, max_steps=25 guardrail.
   - 409 Conflict when worker is busy or offline.
   - Live run_log streaming, stop_run forwarding, and run_finished completion.
3. On-demand CDP MJPEG streaming:
   - Bounded single-slot latest-frame buffer per run_id.
   - stream_control enabled=True on first viewer, enabled=False on disconnect.
4. /ws/ai-bridge bidirectional WebSocket tunnel forwarding.
5. POST /api/runs/{run_id}/artifacts multipart upload -> local disk + GCS mirror.
6. Debounced Supabase worker_machines sync (max once per 20s per machine).
"""
from __future__ import annotations

import asyncio
import base64
import io
import json
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pytest
import websockets
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from webai_dashboard import dashboard_server
from webai_dashboard.dashboard_server import app


class FakeResponse:
    """Minimal stand-in for requests.Response."""

    def __init__(self, status_code: int = 200, payload: Optional[Any] = None) -> None:
        self.status_code = status_code
        self._payload = payload if payload is not None else {}
        self.text = json.dumps(self._payload)

    def json(self) -> Any:
        return self._payload


class FakeStorageAdapter:
    """In-memory GCS StorageAdapter stub for artifact persistence assertions."""

    def __init__(self) -> None:
        self.backend = "gcs"
        self.saved_bytes: Dict[str, Tuple[bytes, Optional[str]]] = {}
        self.saved_json: Dict[str, Any] = {}

    def save_bytes(self, rel_path: str, data: bytes, content_type: Optional[str] = None) -> None:
        self.saved_bytes[rel_path] = (data, content_type)

    def load_bytes(self, rel_path: str) -> Optional[bytes]:
        entry = self.saved_bytes.get(rel_path)
        return entry[0] if entry else None

    def save_json(self, rel_path: str, payload: Any) -> None:
        self.saved_json[rel_path] = payload
        self.saved_bytes[rel_path] = (
            json.dumps(payload).encode("utf-8"),
            "application/json",
        )

    def load_json(self, rel_path: str) -> Optional[Any]:
        return self.saved_json.get(rel_path)

    def list_files(self, prefix: str = "") -> List[str]:
        return [k for k in self.saved_bytes if k.startswith(prefix)]


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Isolate CLIENT_DIR, process_manager, worker_hub, and rate limiters per test."""
    from webai_dashboard.process_manager import PlaybackProcessManager
    from webai_dashboard.worker_hub import WorkerRegistry

    client_dir = tmp_path / "client"
    (client_dir / "recordings").mkdir(parents=True, exist_ok=True)
    (client_dir / "run_autonomous.py").write_text("print('stub')", encoding="utf-8")
    (client_dir / "run_from_task_txt_guided.py").write_text("print('stub')", encoding="utf-8")

    monkeypatch.setattr(dashboard_server, "CLIENT_DIR", client_dir)
    monkeypatch.setenv("WORKER_API_KEY", "test-worker-secret")
    monkeypatch.setenv("WEBAI_DEFAULT_API_KEY", "fallback-worker-secret")

    fake_storage = FakeStorageAdapter()
    monkeypatch.setattr(dashboard_server, "_get_dashboard_storage", lambda: fake_storage)

    pm = PlaybackProcessManager(initial_next_run_id=500)
    pm.set_artifacts_context(client_dir=client_dir, storage_getter=lambda: fake_storage)
    hub = WorkerRegistry()

    monkeypatch.setattr(dashboard_server, "process_manager", pm)
    monkeypatch.setattr(dashboard_server, "worker_hub", hub)
    if hasattr(dashboard_server, "_rate_limiter"):
        dashboard_server._rate_limiter.reset()

    return {
        "client_dir": client_dir,
        "pm": pm,
        "hub": hub,
        "storage": fake_storage,
        "client": TestClient(app),
    }


def _register_worker_payload(machine_id: str = "win-pc-01", machine_name: str = "Office-PC") -> Dict[str, Any]:
    return {
        "type": "register",
        "machine_id": machine_id,
        "machine_name": machine_name,
        "os_info": "Windows 11",
        "cpu_percent": 18.5,
        "ram_percent": 44.2,
    }


class TestWorkerAuthAndMachines:
    """Worker WebSocket authentication, registration, heartbeats, and GET /api/machines."""

    def test_worker_rejects_invalid_key(self, isolated_env) -> None:
        client: TestClient = isolated_env["client"]
        with pytest.raises((WebSocketDisconnect, Exception)):
            with client.websocket_connect("/ws/worker?api_key=wrong-key") as ws:
                ws.send_json(_register_worker_payload())
                ws.receive_json()

    def test_worker_fallback_to_default_api_key(self, isolated_env, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("WORKER_API_KEY", raising=False)
        monkeypatch.setenv("WEBAI_DEFAULT_API_KEY", "fallback-worker-secret")
        client: TestClient = isolated_env["client"]

        with client.websocket_connect("/ws/worker?api_key=fallback-worker-secret") as ws:
            ws.send_json(_register_worker_payload("win-fallback", "Fallback-Box"))
            ack = ws.receive_json()
            assert ack["type"] == "registered"
            assert ack["machine_id"] == "win-fallback"

    def test_worker_registration_heartbeat_and_machines_list(self, isolated_env) -> None:
        client: TestClient = isolated_env["client"]
        with client.websocket_connect("/ws/worker", headers={"X-Worker-Key": "test-worker-secret"}) as ws:
            ws.send_json(_register_worker_payload("win-pc-01", "Workstation-A"))
            ack = ws.receive_json()
            assert ack["type"] == "registered"

            ws.send_json({
                "type": "heartbeat",
                "machine_id": "win-pc-01",
                "cpu_percent": 31.4,
                "ram_percent": 62.0,
            })
            hb_ack = ws.receive_json()
            assert hb_ack["type"] == "heartbeat_ack"

            resp = client.get("/api/machines")
            assert resp.status_code == 200
            machines = resp.json()
            assert machines[0]["machine_id"] == "cloud_run"
            assert machines[0]["status"] == "online"

            remote = next(m for m in machines if m["machine_id"] == "win-pc-01")
            assert remote["machine_name"] == "Workstation-A"
            assert remote["os_info"] == "Windows 11"
            assert remote["status"] == "online"
            assert remote["cpu_percent"] == pytest.approx(31.4, rel=0.01)
            assert remote["ram_percent"] == pytest.approx(62.0, rel=0.01)


class TestTargetedDispatchAndLifecycle:
    """Dispatching autonomous/guided runs to a specific worker, 409 guards, logs, stop, finish."""

    def test_dispatch_autonomous_to_worker_and_conflict_when_busy(
        self, isolated_env, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        client: TestClient = isolated_env["client"]
        monkeypatch.setattr(dashboard_server.requests, "post", lambda *a, **kw: FakeResponse(201, {"id": 901}))

        with client.websocket_connect("/ws/worker?api_key=test-worker-secret") as ws:
            ws.send_json(_register_worker_payload("win-pc-02", "Finance-VM"))
            assert ws.receive_json()["type"] == "registered"

            resp = client.post(
                "/api/automations/autonomous",
                headers={"X-API-Key": "dev-user-key"},
                json={
                    "task": "Extract today's invoice totals",
                    "start_url": " https://invoices.example.com,; ",
                    "save_as_skill": "Invoice Extractor",
                    "target_machine_id": "win-pc-02",
                },
            )
            assert resp.status_code == 200
            body = resp.json()
            run_id = body["run_id"]
            assert body["status"] == "started"
            assert body["machine_id"] == "win-pc-02"

            # Worker receives start_run payload over WebSocket
            job = ws.receive_json()
            assert job["type"] == "start_run"
            assert job["run_id"] == run_id
            assert job["mode"] == "autonomous"
            assert job["start_url"] == "https://invoices.example.com"
            assert job["save_as_skill"] == "Invoice Extractor"
            assert job["max_steps"] == 25

            # Second dispatch to the same busy worker returns 409 Conflict
            conflict = client.post(
                "/api/automations/autonomous",
                headers={"X-API-Key": "dev-user-key"},
                json={
                    "task": "Another task",
                    "target_machine_id": "win-pc-02",
                },
            )
            assert conflict.status_code == 409

            # Stream a log line from worker -> reflected in /api/runs/{run_id}/live
            ws.send_json({
                "type": "run_log",
                "run_id": run_id,
                "level": "INFO",
                "text": "Opened invoices.example.com",
            })
            time.sleep(0.05)

            live = client.get(f"/api/runs/{run_id}/live", headers={"X-API-Key": "dev-user-key"})
            assert live.status_code == 200
            live_data = live.json()
            assert live_data["status"] == "running"
            assert any("Opened invoices.example.com" in row["text"] for row in live_data["logs"])

            # Complete the run -> worker transitions busy -> online
            ws.send_json({
                "type": "run_finished",
                "run_id": run_id,
                "status": "success",
                "returncode": 0,
            })
            time.sleep(0.05)

            machines = client.get("/api/machines").json()
            remote = next(m for m in machines if m["machine_id"] == "win-pc-02")
            assert remote["status"] == "online"
            assert remote["active_run_id"] is None

    def test_dispatch_guided_to_offline_worker_returns_409(
        self, isolated_env, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        client: TestClient = isolated_env["client"]
        monkeypatch.setattr(
            dashboard_server.requests,
            "get",
            lambda url, **kw: FakeResponse(
                200,
                {
                    "steps": [{"action": "open", "url": "https://example.com"}],
                    "base_url": "https://example.com",
                    "name": "Demo Flow",
                },
            ),
        )
        resp = client.post(
            "/api/automations/run",
            headers={"X-API-Key": "dev-user-key"},
            json={"automation_id": 12, "target_machine_id": "offline-box-99"},
        )
        assert resp.status_code == 409

    def test_dispatch_guided_to_online_worker_and_stop(
        self, isolated_env, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        client: TestClient = isolated_env["client"]
        monkeypatch.setattr(
            dashboard_server.requests,
            "get",
            lambda url, **kw: FakeResponse(
                200,
                {
                    "steps": [{"action": "open", "url": "https://example.com/login"}],
                    "base_url": "https://example.com/login, ",
                    "name": "Portal Login",
                },
            ),
        )
        monkeypatch.setattr(dashboard_server.requests, "post", lambda *a, **kw: FakeResponse(201, {"id": 777}))

        with client.websocket_connect("/ws/worker?api_key=test-worker-secret") as ws:
            ws.send_json(_register_worker_payload("win-pc-03", "Ops-Desktop"))
            assert ws.receive_json()["type"] == "registered"

            resp = client.post(
                "/api/automations/run",
                headers={"X-API-Key": "dev-user-key"},
                json={"automation_id": 12, "target_machine_id": "win-pc-03"},
            )
            assert resp.status_code == 200
            run_id = resp.json()["run_id"]

            job = ws.receive_json()
            assert job["type"] == "start_run"
            assert job["mode"] == "guided"
            assert job["start_url"] == "https://example.com/login"
            assert len(job["steps"]) == 1

            stop_resp = client.post(f"/api/runs/{run_id}/stop", headers={"X-API-Key": "dev-user-key"})
            assert stop_resp.status_code == 200
            stop_msg = ws.receive_json()
            assert stop_msg["type"] == "stop_run"
            assert stop_msg["run_id"] == run_id


class TestOnDemandStreamingAndBoundedBuffer:
    """Bounded single-slot latest-frame buffer + stream_control viewer toggling."""

    def test_single_slot_frame_buffer_and_stream_control(self, isolated_env) -> None:
        client: TestClient = isolated_env["client"]
        hub = isolated_env["hub"]
        pm = isolated_env["pm"]

        with client.websocket_connect("/ws/worker?api_key=test-worker-secret") as ws:
            ws.send_json(_register_worker_payload("win-stream", "Stream-Box"))
            assert ws.receive_json()["type"] == "registered"

            run_id = pm.reserve_run_id()
            pm.register_remote_run(run_id=run_id, automation_id=0, execution_id=None, machine_id="win-stream")
            assert hub.reserve_worker_for_run("win-stream", run_id) is True

            # Send two frames: bounded single-slot keeps only the latest bytes
            frame1 = b"\xff\xd8\xff\xe0FRAME_ONE"
            frame2 = b"\xff\xd8\xff\xe0FRAME_TWO"
            ws.send_json({"type": "live_frame", "run_id": run_id, "jpeg_b64": base64.b64encode(frame1).decode("ascii")})
            ws.send_json({"type": "live_frame", "run_id": run_id, "jpeg_b64": base64.b64encode(frame2).decode("ascii")})
            time.sleep(0.05)

            assert hub.get_latest_frame(run_id) == frame2
            assert len(hub._latest_frames) == 1

            # Finish run right after viewer connects so StreamingResponse exits cleanly
            def _finish_soon() -> None:
                time.sleep(0.15)
                pm.complete_remote_run(run_id, status="success", returncode=0, api_url="http://localhost:8000", api_key="k")
                hub.release_worker_from_run("win-stream", run_id)

            t = threading.Thread(target=_finish_soon, daemon=True)
            t.start()

            with client.stream("GET", f"/api/runs/{run_id}/stream.mjpg") as stream_resp:
                assert stream_resp.status_code == 200
                raw_stream = b"".join(stream_resp.iter_bytes())
                assert b"FRAME_TWO" in raw_stream

            t.join(timeout=2)

            # Worker should have received stream_control enabled=True then enabled=False
            ctrl1 = ws.receive_json()
            ctrl2 = ws.receive_json()
            assert ctrl1 == {"type": "stream_control", "run_id": run_id, "enabled": True}
            assert ctrl2 == {"type": "stream_control", "run_id": run_id, "enabled": False}


class TestAiBridgeTunnel:
    """/ws/ai-bridge forwards bidirectional messages to internal AI WS server."""

    def test_ai_bridge_forwards_frames(self, isolated_env, monkeypatch: pytest.MonkeyPatch) -> None:
        client: TestClient = isolated_env["client"]
        received_on_upstream: List[str] = []

        async def upstream_handler(ws):
            msg = await ws.recv()
            received_on_upstream.append(msg)
            await ws.send(json.dumps({"type": "command", "action": "click", "echo": json.loads(msg)}))

        loop = asyncio.new_event_loop()
        ready = threading.Event()
        port_holder: Dict[str, int] = {}

        def run_server() -> None:
            asyncio.set_event_loop(loop)

            async def runner() -> None:
                srv = await websockets.serve(upstream_handler, "127.0.0.1", 0, max_size=None)
                port_holder["port"] = srv.sockets[0].getsockname()[1]
                ready.set()
                try:
                    await asyncio.Future()
                except asyncio.CancelledError:
                    srv.close()
                    await srv.wait_closed()

            task = loop.create_task(runner())
            try:
                loop.run_forever()
            finally:
                task.cancel()
                loop.run_until_complete(asyncio.sleep(0))
                loop.close()

        t = threading.Thread(target=run_server, daemon=True)
        t.start()
        assert ready.wait(timeout=5)

        try:
            monkeypatch.setattr(dashboard_server, "AI_SERVER_HOST", "127.0.0.1")
            monkeypatch.setattr(dashboard_server, "AI_SERVER_PORT", port_holder["port"])

            with client.websocket_connect("/ws/ai-bridge?key=cloud-session-token") as ws:
                ws.send_text(json.dumps({"type": "task-start", "task": "Click Submit"}))
                reply = json.loads(ws.receive_text())
                assert reply["type"] == "command"
                assert reply["action"] == "click"
                assert reply["echo"]["task"] == "Click Submit"
                assert len(received_on_upstream) == 1
        finally:
            loop.call_soon_threadsafe(loop.stop)
            t.join(timeout=2)


class TestRemoteArtifactsUpload:
    """POST /api/runs/{run_id}/artifacts authenticates worker and persists local + GCS."""

    def test_upload_artifacts_requires_worker_key(self, isolated_env) -> None:
        client: TestClient = isolated_env["client"]
        resp = client.post(
            "/api/runs/501/artifacts",
            headers={"X-Worker-Key": "bad-key"},
            files={"output_json": ("run_501_output.json", b"{}", "application/json")},
        )
        assert resp.status_code == 401

    def test_upload_artifacts_writes_local_and_gcs(self, isolated_env) -> None:
        client: TestClient = isolated_env["client"]
        client_dir: Path = isolated_env["client_dir"]
        storage: FakeStorageAdapter = isolated_env["storage"]

        output_payload = json.dumps({
            "run_id": 501,
            "result": {"success": True, "summary": "Extracted 10 rows"},
            "export_file": {
                "filename": "invoices.xlsx",
                "rel_path": "recordings/run_501_export.xlsx",
                "content_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            },
        }).encode("utf-8")
        logs_payload = json.dumps({"run_id": 501, "status": "success", "logs": []}).encode("utf-8")

        resp = client.post(
            "/api/runs/501/artifacts",
            headers={"X-Worker-Key": "test-worker-secret"},
            files={
                "recording_webm": ("run_501.webm", b"WEBM_BYTES", "video/webm"),
                "failure_png": ("run_501.png", b"PNG_BYTES", "image/png"),
                "output_json": ("run_501_output.json", output_payload, "application/json"),
                "logs_json": ("run_501_logs.json", logs_payload, "application/json"),
                "export_file": ("invoices.xlsx", b"XLSX_BYTES", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["run_id"] == 501
        assert len(data["saved"]) == 5

        assert (client_dir / "recordings" / "run_501.webm").read_bytes() == b"WEBM_BYTES"
        assert (client_dir / "recordings" / "run_501.png").read_bytes() == b"PNG_BYTES"
        assert (client_dir / "recordings" / "run_501_export.xlsx").read_bytes() == b"XLSX_BYTES"
        assert "recordings/run_501.webm" in storage.saved_bytes
        assert "recordings/run_501_export.xlsx" in storage.saved_bytes
        assert "recordings/run_501_output.json" in storage.saved_json


class TestSupabaseHeartbeatDebounce:
    """Supabase worker_machines sync is debounced to at most once every 20s per machine."""

    def test_supabase_upsert_debounced(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from webai_dashboard.worker_hub import WorkerRegistry

        calls: List[str] = []

        class StubSession:
            def post(self, url, json=None, headers=None, timeout=5):
                calls.append(url)
                return FakeResponse(201, json)

        hub = WorkerRegistry(
            supabase_url="https://demo.supabase.co",
            supabase_key="anon-key",
            http_client=StubSession(),
            supabase_debounce_sec=20.0,
        )
        hub.register_worker(
            machine_id="win-sb-01",
            machine_name="SB-PC",
            os_info="Windows 11",
            cpu_percent=10.0,
            ram_percent=20.0,
            websocket=object(),
        )
        # Rapid heartbeats within 20s must not trigger additional DB upserts
        hub.update_heartbeat("win-sb-01", cpu_percent=15.0, ram_percent=25.0)
        hub.update_heartbeat("win-sb-01", cpu_percent=18.0, ram_percent=28.0)
        assert len(calls) == 1


class TestRemoteWorkerAgentHelpers:
    """Unit tests for standalone worker/webai_worker.py URL, export, and upload helpers."""

    def test_url_normalization_and_artifact_upload(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import sys
        repo_root = Path(__file__).resolve().parents[2]
        if str(repo_root) not in sys.path:
            sys.path.insert(0, str(repo_root))

        from worker import webai_worker

        ws_url, http_url = webai_worker.normalize_control_plane_urls(
            "https://webai-dashboard-brain-ugx5v2g5dq-el.a.run.app/"
        )
        assert ws_url == "wss://webai-dashboard-brain-ugx5v2g5dq-el.a.run.app"
        assert http_url == "https://webai-dashboard-brain-ugx5v2g5dq-el.a.run.app"

        client_dir = tmp_path / "webai_playwright_python"
        rec_dir = client_dir / "recordings"
        rec_dir.mkdir(parents=True, exist_ok=True)
        (rec_dir / "run_601.webm").write_bytes(b"WEBM")
        (rec_dir / "run_601_output.json").write_text('{"run_id": 601}', encoding="utf-8")
        run_start_ts = time.time() - 1.0
        export_xlsx = client_dir / "report.xlsx"
        export_xlsx.write_bytes(b"XLSX")

        posted: Dict[str, Any] = {}

        def fake_post(url: str, headers=None, files=None, timeout=None):
            posted["url"] = url
            posted["headers"] = headers
            posted["fields"] = sorted(files.keys())
            return FakeResponse(200, {"status": "ok"})

        monkeypatch.setattr(webai_worker.requests, "post", fake_post)
        webai_worker.upload_run_artifacts(
            http_base=http_url,
            worker_key="worker-secret",
            client_dir=client_dir,
            run_id=601,
            run_start_ts=run_start_ts,
            captured_logs=[{"offset_sec": 0.1, "level": "INFO", "text": "done"}],
            final_status="success",
            elapsed_sec=1.2,
        )

        assert posted["url"] == "https://webai-dashboard-brain-ugx5v2g5dq-el.a.run.app/api/runs/601/artifacts"
        assert posted["headers"] == {"X-Worker-Key": "worker-secret"}
        assert set(posted["fields"]) == {"recording_webm", "output_json", "logs_json", "export_file"}

    def test_recording_mode_and_retention_days_config_and_execute_job(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import sys
        repo_root = Path(__file__).resolve().parents[2]
        if str(repo_root) not in sys.path:
            sys.path.insert(0, str(repo_root))

        from worker import webai_worker

        monkeypatch.setattr(webai_worker, "load_dotenv", lambda *_a, **_kw: False)
        monkeypatch.setenv("CONTROL_PLANE_URL", "https://example.run.app")
        monkeypatch.setenv("WORKER_API_KEY", "secret")
        monkeypatch.setenv("MACHINE_ID", "win-rec")
        monkeypatch.delenv("WEBAI_RECORDING_MODE", raising=False)
        monkeypatch.delenv("WEBAI_RETENTION_DAYS", raising=False)

        agent_default = webai_worker.RemoteWorkerAgent()
        assert agent_default.recording_mode == "all_jobs"
        assert agent_default.retention_days == 7

        monkeypatch.setenv("WEBAI_RECORDING_MODE", "  FAILED_ONLY ")
        monkeypatch.setenv("WEBAI_RETENTION_DAYS", "14")
        agent_custom = webai_worker.RemoteWorkerAgent()
        assert agent_custom.recording_mode == "failed_only"
        assert agent_custom.retention_days == 14

        monkeypatch.setenv("WEBAI_RECORDING_MODE", "")
        monkeypatch.setenv("WEBAI_RETENTION_DAYS", "0")
        agent_clamped = webai_worker.RemoteWorkerAgent()
        assert agent_clamped.recording_mode == "all_jobs"
        assert agent_clamped.retention_days == 1

        monkeypatch.setenv("WEBAI_RETENTION_DAYS", "invalid")
        agent_invalid = webai_worker.RemoteWorkerAgent()
        assert agent_invalid.retention_days == 7

        client_dir = tmp_path / "webai_playwright_python"
        (client_dir / "recordings").mkdir(parents=True, exist_ok=True)
        monkeypatch.setattr(webai_worker, "CLIENT_DIR", client_dir)
        monkeypatch.setattr(webai_worker, "upload_run_artifacts", lambda **_kw: None)

        captured_envs: List[Dict[str, str]] = []

        class FakeStdout:
            def readline(self) -> str:
                return ""

        class FakeProc:
            def __init__(self) -> None:
                self.stdout = FakeStdout()

            def poll(self) -> int:
                return 0

            def wait(self) -> int:
                return 0

        def fake_popen(_cmd: List[str], **kwargs: Any) -> FakeProc:
            captured_envs.append(dict(kwargs["env"]))
            return FakeProc()

        monkeypatch.setattr(webai_worker.subprocess, "Popen", fake_popen)

        class FakeWorkerWS:
            async def send(self, _raw: str) -> None:
                return None

        asyncio.run(agent_default._execute_job(FakeWorkerWS(), {
            "run_id": 602,
            "mode": "autonomous",
            "task_text": "Open https://example.com",
        }))
        assert captured_envs[-1]["WEBAI_RECORDING_MODE"] == "all_jobs"
        assert captured_envs[-1]["WEBAI_RETENTION_DAYS"] == "7"

        asyncio.run(agent_default._execute_job(FakeWorkerWS(), {
            "run_id": 603,
            "mode": "autonomous",
            "task_text": "Open https://example.com",
            "recording_mode": "screenshot_only",
            "retention_days": 3,
        }))
        assert captured_envs[-1]["WEBAI_RECORDING_MODE"] == "screenshot_only"
        assert captured_envs[-1]["WEBAI_RETENTION_DAYS"] == "3"

    def test_upload_run_artifacts_warns_when_webm_missing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        import sys
        repo_root = Path(__file__).resolve().parents[2]
        if str(repo_root) not in sys.path:
            sys.path.insert(0, str(repo_root))

        from worker import webai_worker

        client_dir = tmp_path / "webai_playwright_python"
        rec_dir = client_dir / "recordings"
        rec_dir.mkdir(parents=True, exist_ok=True)
        (rec_dir / "run_604_output.json").write_text('{"run_id": 604}', encoding="utf-8")

        posted: Dict[str, Any] = {}

        def fake_post(url: str, headers=None, files=None, timeout=None):
            posted["fields"] = sorted(files.keys())
            return FakeResponse(200, {"status": "ok"})

        monkeypatch.setattr(webai_worker.requests, "post", fake_post)
        webai_worker.upload_run_artifacts(
            http_base="https://example.run.app",
            worker_key="worker-secret",
            client_dir=client_dir,
            run_id=604,
            run_start_ts=time.time() - 1.0,
            captured_logs=[{"offset_sec": 0.1, "level": "INFO", "text": "done"}],
            final_status="success",
            elapsed_sec=1.0,
        )

        out = capsys.readouterr().out
        assert "run_604.webm" in out
        assert "recording_webm" not in posted["fields"]
        assert set(posted["fields"]) == {"output_json", "logs_json"}


class TestNonInteractiveAndArtifactPropagation:
    """Rule 7 TDVC tests for non-interactive runner completion and extracted artifact propagation."""

    @staticmethod
    def _ensure_client_importable(monkeypatch: pytest.MonkeyPatch, fake_cm: Any = None) -> None:
        import sys
        import types

        repo_root = Path(__file__).resolve().parents[2]
        client_root = repo_root / "webai_playwright_python"
        if str(client_root) not in sys.path:
            sys.path.insert(0, str(client_root))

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
                fake_pw_async.async_playwright = (lambda: fake_cm) if fake_cm is not None else (lambda: None)
                monkeypatch.setitem(sys.modules, "playwright", fake_pw)
                monkeypatch.setitem(sys.modules, "playwright.async_api", fake_pw_async)
                return

        if fake_cm is not None:
            import playwright.async_api as pw_async
            monkeypatch.setattr(pw_async, "async_playwright", lambda: fake_cm)

    def test_run_autonomous_skips_input_when_non_interactive(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import builtins

        class FakePage:
            def __init__(self) -> None:
                self.__extracted_data__ = {"summary": "ok"}

            async def goto(self, _url: str, **_kwargs: Any) -> None:
                return None

        class FakeContext:
            def __init__(self) -> None:
                self.page = FakePage()

            async def new_page(self) -> FakePage:
                return self.page

        class FakeBrowser:
            async def new_context(self, **_kwargs: Any) -> FakeContext:
                return FakeContext()

            async def close(self) -> None:
                return None

        class FakeChromium:
            async def launch(self, **_kwargs: Any) -> FakeBrowser:
                return FakeBrowser()

        class FakePlaywrightCM:
            def __init__(self) -> None:
                self.chromium = FakeChromium()

            async def __aenter__(self) -> "FakePlaywrightCM":
                return self

            async def __aexit__(self, *_args: Any) -> None:
                return None

        self._ensure_client_importable(monkeypatch, fake_cm=FakePlaywrightCM())

        import importlib
        import run_autonomous
        ai_mod = importlib.import_module("webai_playwright.ai")
        jr_mod = importlib.import_module("webai_playwright.job_recorder")

        task_file = tmp_path / "generated_task.txt"
        task_file.write_text("Open https://example.com\nExtract heading", encoding="utf-8")
        (tmp_path / "recordings").mkdir(parents=True, exist_ok=True)

        monkeypatch.setattr(run_autonomous, "CLIENT_DIR", tmp_path)
        monkeypatch.setattr(run_autonomous, "_resolve_task_file", lambda: task_file)
        monkeypatch.setenv("WEBAI_NON_INTERACTIVE", "1")
        monkeypatch.delenv("WEBAI_SAVE_SKILL_NAME", raising=False)
        monkeypatch.setenv("TOKEN", "test-token")

        def _forbid_input(*_args: Any, **_kwargs: Any) -> str:
            raise AssertionError("input() must not be called when WEBAI_NON_INTERACTIVE=1")

        monkeypatch.setattr(builtins, "input", _forbid_input)

        async def fake_ai(*_args: Any, **_kwargs: Any) -> Dict[str, Any]:
            return {
                "type": "task-complete",
                "success": True,
                "result": "done",
                "action_history": [{"action": "click", "target": {"by": "text", "text": "Go"}}],
            }

        monkeypatch.setattr(ai_mod, "ai", fake_ai)
        monkeypatch.setattr(jr_mod, "resolve_recording_config", lambda: {"recording_mode": "off", "run_id": 888, "execution_id": None, "retention_days": 7})

        async def fake_create_ctx(browser: Any, **_kwargs: Any) -> FakeContext:
            return await browser.new_context()

        async def fake_finalize(**_kwargs: Any) -> None:
            return None

        monkeypatch.setattr(jr_mod, "create_recorded_context", fake_create_ctx)
        monkeypatch.setattr(jr_mod, "finalize_job_recording", fake_finalize)

        asyncio.run(run_autonomous.main())
        assert (tmp_path / "recordings" / "run_888_output.json").exists()

    def test_worker_execute_job_sets_non_interactive_and_devnull(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import subprocess
        import sys

        repo_root = Path(__file__).resolve().parents[2]
        if str(repo_root) not in sys.path:
            sys.path.insert(0, str(repo_root))

        from worker import webai_worker

        client_dir = tmp_path / "webai_playwright_python"
        (client_dir / "recordings").mkdir(parents=True, exist_ok=True)
        monkeypatch.setattr(webai_worker, "CLIENT_DIR", client_dir)
        monkeypatch.setattr(webai_worker, "upload_run_artifacts", lambda **_kw: None)

        captured_popen: Dict[str, Any] = {}

        class FakeStdout:
            def readline(self) -> str:
                return ""

        class FakeProc:
            def __init__(self) -> None:
                self.stdout = FakeStdout()

            def poll(self) -> int:
                return 0

            def wait(self) -> int:
                return 0

        def fake_popen(cmd: List[str], **kwargs: Any) -> FakeProc:
            captured_popen["cmd"] = cmd
            captured_popen["kwargs"] = kwargs
            return FakeProc()

        monkeypatch.setattr(webai_worker.subprocess, "Popen", fake_popen)

        class FakeWorkerWS:
            async def send(self, _raw: str) -> None:
                return None

        monkeypatch.setenv("CONTROL_PLANE_URL", "https://example.run.app")
        monkeypatch.setenv("WORKER_API_KEY", "secret")
        monkeypatch.setenv("MACHINE_ID", "win-test")
        agent = webai_worker.RemoteWorkerAgent()
        asyncio.run(agent._execute_job(FakeWorkerWS(), {
            "run_id": 902,
            "mode": "autonomous",
            "task_text": "Open https://example.com",
        }))

        assert captured_popen["kwargs"].get("stdin") == subprocess.DEVNULL
        assert captured_popen["kwargs"]["env"].get("WEBAI_NON_INTERACTIVE") == "1"

    def test_server_propagates_extracted_files_and_ai_materializes_them(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self._ensure_client_importable(monkeypatch)

        import importlib
        from webai_local_server import local_webai_server_guided as srv
        ai_mod = importlib.import_module("webai_playwright.ai")

        server_out_xlsx = tmp_path / "server_side" / "courses.xlsx"
        client_dir = tmp_path / "worker_client"
        (client_dir / "recordings").mkdir(parents=True, exist_ok=True)

        class FakeServerWS:
            def __init__(self) -> None:
                self.path = "/?key=test"
                self.sent: List[Dict[str, Any]] = []
                self._incoming: asyncio.Queue[str] = asyncio.Queue()
                self._incoming.put_nowait(json.dumps({
                    "type": "task-start",
                    "taskId": "task-extract-1",
                    "task": "Extract courses table to excel",
                    "options": {},
                }))

            async def recv(self) -> str:
                return await self._incoming.get()

            async def send(self, raw: str) -> None:
                msg = json.loads(raw)
                self.sent.append(msg)
                if msg.get("type") == "command-request":
                    cmd = msg.get("name")
                    idx = msg.get("index")
                    if cmd == "getCurrentUrl":
                        res: Any = "https://example.com/courses"
                    elif cmd == "getTitle":
                        res = "Courses"
                    elif cmd == "getInteractiveElements":
                        res = []
                    elif cmd == "extract_table":
                        res = {"data": [{"Course": "AI 101", "Credits": 3}]}
                    else:
                        res = {}
                    await self._incoming.put(json.dumps({
                        "type": "command-response",
                        "taskId": msg.get("taskId"),
                        "index": idx,
                        "result": res,
                    }))

        llm_calls = 0

        async def fake_llm_plan_chat(*_args: Any, **_kwargs: Any) -> str:
            nonlocal llm_calls
            llm_calls += 1
            return json.dumps([
                {
                    "action": "extract_table",
                    "target": {"by": "css", "css": "table"},
                    "format": "excel",
                    "name": "courses",
                    "filepath": str(server_out_xlsx),
                },
                {"action": "done", "summary": "Extracted courses table"},
            ])

        monkeypatch.setattr(srv, "llm_plan_chat", fake_llm_plan_chat)
        monkeypatch.setattr(srv, "fetch_runtime_settings", lambda: {})
        monkeypatch.setattr(
            srv,
            "_resolve_extraction_filepath",
            lambda fp: str((tmp_path / "server_side" / Path(fp).name)) if fp and not Path(fp).is_absolute() else fp,
        )

        ws = FakeServerWS()
        asyncio.run(srv.handle_client(ws))

        completes = [m for m in ws.sent if m.get("type") == "task-complete"]
        assert len(completes) == 1
        completion = completes[0]
        assert completion["success"] is True
        assert completion.get("extracted_data", {}).get("courses") == [{"Course": "AI 101", "Credits": 3}]
        extracted_files = completion.get("extracted_files") or []
        by_name = {item["filename"]: item for item in extracted_files}
        assert "courses.xlsx" in by_name
        decoded_bytes = base64.b64decode(by_name["courses.xlsx"]["content_b64"])
        assert decoded_bytes == server_out_xlsx.read_bytes()

        class FakeClientPage:
            pass

        fake_page = FakeClientPage()
        monkeypatch.setattr(ai_mod, "CLIENT_DIR", client_dir)
        monkeypatch.setenv("WEBAI_RUN_ID", "777")
        monkeypatch.setenv("TOKEN", "test-token")

        async def fake_send_task_start(*_args: Any, **_kwargs: Any) -> None:
            return None

        async def fake_listen(_task_id: str, handler: Any) -> None:
            msg = dict(completion)
            msg["taskId"] = _task_id
            await handler(msg)

        monkeypatch.setattr(ai_mod, "_send_task_start", fake_send_task_start)
        monkeypatch.setattr(ai_mod, "listen", fake_listen)
        monkeypatch.setattr(ai_mod, "start_live_screencast", lambda *_a, **_kw: asyncio.sleep(0))

        returned = asyncio.run(ai_mod.ai("Extract courses", page=fake_page))
        assert returned["success"] is True
        assert getattr(fake_page, "__extracted_data__", {}).get("courses") == [{"Course": "AI 101", "Credits": 3}]
        assert (client_dir / "courses.xlsx").read_bytes() == decoded_bytes
        assert (client_dir / "recordings" / "run_777_export.xlsx").read_bytes() == decoded_bytes


class TestWebSocketKeepaliveAndTargetLocator:
    """Rule 7 TDVC tests for WebSocket keepalive, graceful close after task-complete, and _target_locator await."""

    def test_websocket_client_get_ws_keepalive_and_send_retry(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import importlib

        TestNonInteractiveAndArtifactPropagation._ensure_client_importable(monkeypatch)
        ws_mod = importlib.import_module("webai_playwright.websocket_client")

        connect_calls: List[Dict[str, Any]] = []
        sent_payloads: List[str] = []

        class FirstClosedWS:
            closed = False
            close_code = None

            async def send(self, _data: str) -> None:
                raise websockets.exceptions.ConnectionClosed(None, None)

            async def close(self) -> None:
                self.closed = True

        class SecondOpenWS:
            closed = False
            close_code = None

            async def send(self, data: str) -> None:
                sent_payloads.append(data)

            async def close(self) -> None:
                self.closed = True

        ws_instances = [FirstClosedWS(), SecondOpenWS()]

        async def fake_connect(url: str, **kwargs: Any) -> Any:
            connect_calls.append({"url": url, "kwargs": kwargs})
            return ws_instances.pop(0)

        monkeypatch.setattr(ws_mod, "_ws", None)
        monkeypatch.setattr(ws_mod, "websocket_url", lambda: "ws://127.0.0.1:8765/api?token=abc")
        monkeypatch.setattr(ws_mod.websockets, "connect", fake_connect)

        async def _run() -> None:
            ws1 = await ws_mod.get_ws()
            assert ws1 is not None
            await ws_mod.send_message({"type": "ping-test"})

        asyncio.run(_run())

        assert len(connect_calls) == 2
        kwargs = connect_calls[0]["kwargs"]
        assert kwargs.get("max_size") is None
        assert kwargs.get("ping_interval") == 20
        assert kwargs.get("ping_timeout") == 120
        assert kwargs.get("close_timeout") == 10
        assert len(sent_payloads) == 1
        assert json.loads(sent_payloads[0]) == {"type": "ping-test"}

    def test_ai_returns_completion_if_ws_closes_after_task_complete(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import importlib

        TestNonInteractiveAndArtifactPropagation._ensure_client_importable(monkeypatch)
        ai_mod = importlib.import_module("webai_playwright.ai")

        class FakePage:
            pass

        monkeypatch.setenv("TOKEN", "test-token")
        monkeypatch.delenv("WEBAI_RUN_ID", raising=False)

        async def fake_send_task_start(*_args: Any, **_kwargs: Any) -> None:
            return None

        async def fake_listen(task_id: str, handler: Any) -> None:
            await handler({
                "type": "task-complete",
                "taskId": task_id,
                "success": True,
                "result": "done",
            })
            raise websockets.exceptions.ConnectionClosedError(None, None)

        monkeypatch.setattr(ai_mod, "_send_task_start", fake_send_task_start)
        monkeypatch.setattr(ai_mod, "listen", fake_listen)

        result = asyncio.run(ai_mod.ai("Verify graceful close", page=FakePage()))
        assert result["type"] == "task-complete"
        assert result["success"] is True
        assert result["result"] == "done"

    def test_select_smart_awaits_target_locator_without_warning(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import importlib
        import warnings

        TestNonInteractiveAndArtifactPropagation._ensure_client_importable(monkeypatch)
        pw_mod = importlib.import_module("webai_playwright.playwright_actions")

        selected: List[str] = []

        class FakeDropdownLocator:
            def __init__(self) -> None:
                self.first = self

            async def evaluate(self, _script: str) -> str:
                return "select"

            async def select_option(self, label: Optional[str] = None, value: Optional[str] = None) -> None:
                selected.append(label or value or "")

        class FakePage:
            def get_by_label(self, _label: str, exact: bool = False) -> FakeDropdownLocator:
                return FakeDropdownLocator()

            async def wait_for_timeout(self, _ms: int) -> None:
                return None

            async def wait_for_load_state(self, *_args: Any, **_kwargs: Any) -> None:
                return None

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", RuntimeWarning)
            ok = asyncio.run(pw_mod.select_smart(FakePage(), {"by": "label", "label": "Country"}, "India"))

        assert ok is True
        assert selected == ["India"]
        unawaited = [w for w in caught if "_target_locator" in str(w.message)]
        assert unawaited == []

    def test_ai_bridge_uses_keepalive_and_closes_cleanly(
        self, isolated_env, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        client: TestClient = isolated_env["client"]
        connect_calls: List[Dict[str, Any]] = []

        class FakeUpstreamWS:
            def __init__(self) -> None:
                self._msgs = ['{"type": "task-complete", "success": true}']

            async def __aenter__(self) -> "FakeUpstreamWS":
                return self

            async def __aexit__(self, *_args: Any) -> None:
                return None

            async def send(self, _data: Any) -> None:
                return None

            def __aiter__(self) -> "FakeUpstreamWS":
                return self

            async def __anext__(self) -> str:
                if not self._msgs:
                    raise StopAsyncIteration
                return self._msgs.pop(0)

        def fake_connect(url: str, **kwargs: Any) -> FakeUpstreamWS:
            connect_calls.append({"url": url, "kwargs": kwargs})
            return FakeUpstreamWS()

        monkeypatch.setattr(dashboard_server.websockets, "connect", fake_connect)

        with client.websocket_connect("/ws/ai-bridge?key=test") as ws:
            msg = ws.receive_json()
            assert msg["type"] == "task-complete"
            assert msg["success"] is True

        assert len(connect_calls) == 1
        kwargs = connect_calls[0]["kwargs"]
        assert kwargs.get("max_size") is None
        assert kwargs.get("ping_interval") == 20
        assert kwargs.get("ping_timeout") == 120
        assert kwargs.get("close_timeout") == 10


class TestExportReconciliationAndRemoteNullExecutionUX:
    """Rule 7 TDVC tests for run-9763245 export metadata reconciliation and null execution_id UX."""

    def test_upload_artifacts_reconciles_stale_docx_metadata_to_xlsx(
        self, isolated_env
    ) -> None:
        client: TestClient = isolated_env["client"]
        client_dir: Path = isolated_env["client_dir"]
        storage: FakeStorageAdapter = isolated_env["storage"]

        stale_output = json.dumps({
            "run_id": 9763245,
            "result": {"success": True, "summary": "Extracted courses"},
            "export_file": {
                "filename": "extracted_output.docx",
                "rel_path": "recordings/run_9763245_export.docx",
                "content_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                "size_bytes": 123,
            },
        }).encode("utf-8")

        resp = client.post(
            "/api/runs/9763245/artifacts",
            headers={"X-Worker-Key": "test-worker-secret"},
            files={
                "output_json": ("run_9763245_output.json", stale_output, "application/json"),
                "export_file": (
                    "courses.xlsx",
                    b"PK\x03\x04REAL_XLSX",
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                ),
            },
        )
        assert resp.status_code == 200

        local_out = json.loads((client_dir / "recordings" / "run_9763245_output.json").read_text(encoding="utf-8"))
        assert local_out["export_file"]["rel_path"] == "recordings/run_9763245_export.xlsx"
        assert local_out["export_file"]["filename"] == "courses.xlsx"
        assert local_out["export_file"]["content_type"] == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        assert local_out["export_file"]["size_bytes"] == len(b"PK\x03\x04REAL_XLSX")

        gcs_out = storage.saved_json["recordings/run_9763245_output.json"]
        assert gcs_out["export_file"]["rel_path"] == "recordings/run_9763245_export.xlsx"

        dl = client.get("/api/runs/9763245/export", headers={"X-API-Key": "dev-user-key"})
        assert dl.status_code == 200
        assert dl.content == b"PK\x03\x04REAL_XLSX"
        assert "spreadsheetml.sheet" in dl.headers.get("content-type", "")

    def test_resolve_export_meta_falls_back_when_output_json_rel_path_missing(
        self, isolated_env
    ) -> None:
        client: TestClient = isolated_env["client"]
        storage: FakeStorageAdapter = isolated_env["storage"]

        storage.save_json("recordings/run_9763246_output.json", {
            "run_id": 9763246,
            "result": {"success": True},
            "export_file": {
                "filename": "extracted_output.docx",
                "rel_path": "recordings/run_9763246_export.docx",
                "content_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            },
        })
        storage.save_bytes(
            "recordings/run_9763246_export.xlsx",
            b"PK\x03\x04GCS_XLSX",
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

        live_resp = client.get("/api/runs/9763246/live", headers={"X-API-Key": "dev-user-key"})
        assert live_resp.status_code == 200
        assert live_resp.json()["export_file"]["rel_path"] == "recordings/run_9763246_export.xlsx"

        dl = client.get("/api/runs/9763246/export", headers={"X-API-Key": "dev-user-key"})
        assert dl.status_code == 200
        assert dl.content == b"PK\x03\x04GCS_XLSX"

    def test_remote_run_finished_null_execution_updates_runs_live_and_persists_output(
        self, isolated_env, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        client: TestClient = isolated_env["client"]
        client_dir: Path = isolated_env["client_dir"]
        storage: FakeStorageAdapter = isolated_env["storage"]

        # Simulate API server rejecting automation_id=0 FK so execution_id is None
        monkeypatch.setattr(dashboard_server.requests, "post", lambda *a, **kw: FakeResponse(404, {"detail": "not found"}))
        monkeypatch.setattr(dashboard_server.requests, "get", lambda *a, **kw: FakeResponse(200, []))

        with client.websocket_connect("/ws/worker?api_key=test-worker-secret") as ws:
            ws.send_json(_register_worker_payload("win-null-exec", "Worker-NullExec"))
            assert ws.receive_json()["type"] == "registered"

            resp = client.post(
                "/api/automations/autonomous",
                headers={"X-API-Key": "dev-user-key"},
                json={
                    "task": "Extract SASTRA courses",
                    "start_url": "https://sastra.edu",
                    "target_machine_id": "win-null-exec",
                },
            )
            assert resp.status_code == 200
            body = resp.json()
            assert body["execution_id"] is None
            run_id = body["run_id"]
            job_msg = ws.receive_json()
            assert job_msg["type"] == "start_run"

            ws.send_json({
                "type": "run_finished",
                "run_id": run_id,
                "machine_id": "win-null-exec",
                "status": "success",
                "returncode": 0,
            })

            run_row: Dict[str, Any] = {}
            for _ in range(40):
                runs_resp = client.get("/api/runs")
                assert runs_resp.status_code == 200
                run_row = next(r for r in runs_resp.json() if r["run_id"] == run_id)
                if run_row["status"] != "running":
                    break
                time.sleep(0.025)
            assert run_row["status"] == "success"
            assert run_row["execution_id"] is None
            assert "SASTRA" in run_row["task_summary"]

            live_resp = client.get(f"/api/runs/{run_id}/live", headers={"X-API-Key": "dev-user-key"})
            assert live_resp.status_code == 200
            live_data = live_resp.json()
            assert live_data["status"] == "success"
            assert live_data["execution_id"] is None
            assert isinstance(live_data["output_data"], dict)
            assert (client_dir / "recordings" / f"run_{run_id}_output.json").exists()
            assert f"recordings/run_{run_id}_output.json" in storage.saved_json

            execs_resp = client.get("/api/executions", headers={"X-API-Key": "dev-user-key"})
            assert execs_resp.status_code == 200

    def test_app_js_clears_stale_tracked_runs_and_null_execution_placeholders(self) -> None:
        app_js = (dashboard_server.STATIC_DIR / "app.js").read_text(encoding="utf-8")
        assert "r.status !== \"running\"" in app_js or "run.status !== \"running\"" in app_js
        assert "(e.live_status || e.status) === \"running\"" in app_js
        assert "No extracted output was produced by this run." in app_js
        assert "No video or screenshot was retained for this completed run." in app_js




