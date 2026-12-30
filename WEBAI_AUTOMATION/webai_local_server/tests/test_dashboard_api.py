"""
QA suite for the WebAI Dashboard Server (webai_dashboard).

Covers two layers:

1. **Unit tests (offline, always run):** helper functions (step validation,
   base-URL derivation, task-text generation), auth enforcement, health
   endpoint shape, and upstream-failure handling. The API server is replaced
   by monkeypatched `requests` stubs — no live services required.

2. **Integration tests (auto-skipped when the API server is offline):**
   exercised against a real API server on WEBAI_API_URL (default
   http://localhost:8000) using the QA credentials from WEBAI_QA_API_KEY.
   These validate the proxy chain end-to-end without launching a browser.

Run with:
    cd webai_local_server
    ..\\webai_playwright_python\\.venv\\Scripts\\python.exe -m pytest tests/test_dashboard_api.py -v
"""
import io
import json
import os
from typing import Any, Dict, List, Optional

import pytest
import requests
from fastapi.testclient import TestClient

from webai_dashboard import dashboard_server
from webai_dashboard.dashboard_server import (
    app,
    build_task_text,
    derive_base_url,
    validate_steps_payload,
)

client = TestClient(app)

# ---------------------------------------------------------------------------
# Fixtures & stubs
# ---------------------------------------------------------------------------

API_KEY = os.getenv("WEBAI_QA_API_KEY", "o3-pxCyR0eY8dqI-iCHW6AVGGwrjQU8aJw-VBIt1f-8")
AUTH_HEADERS = {"X-API-Key": API_KEY}

SAMPLE_STEPS: List[Dict[str, Any]] = [
    {"action": "open", "url": "https://example.com/", "name": None, "value": None},
    {"action": "click", "url": "https://example.com/page", "name": "Go", "value": None},
    {"action": "type", "url": None, "name": "q", "value": "hello"},
]


class FakeResponse:
    """Minimal stand-in for `requests.Response` used by monkeypatched stubs."""

    def __init__(self, status_code: int = 200, payload: Optional[Any] = None) -> None:
        self.status_code = status_code
        self._payload = payload if payload is not None else {}
        self.text = json.dumps(self._payload)

    def json(self) -> Any:
        return self._payload


# ---------------------------------------------------------------------------
# Unit tests — pure helpers
# ---------------------------------------------------------------------------

class TestValidateStepsPayload:
    """Step-payload validation for the import endpoint."""

    def test_valid_steps_pass_through(self) -> None:
        assert validate_steps_payload(SAMPLE_STEPS) == SAMPLE_STEPS

    def test_rejects_non_list(self) -> None:
        with pytest.raises(Exception) as exc_info:
            validate_steps_payload({"action": "open"})
        assert getattr(exc_info.value, "status_code", None) == 422

    def test_rejects_empty_list(self) -> None:
        with pytest.raises(Exception) as exc_info:
            validate_steps_payload([])
        assert getattr(exc_info.value, "status_code", None) == 422

    def test_rejects_step_without_action(self) -> None:
        with pytest.raises(Exception) as exc_info:
            validate_steps_payload([{"url": "https://example.com"}])
        assert getattr(exc_info.value, "status_code", None) == 422


class TestDeriveBaseUrl:
    """Base-URL derivation from recorded steps."""

    def test_first_http_url_wins(self) -> None:
        assert derive_base_url(SAMPLE_STEPS) == "https://example.com/"

    def test_returns_none_without_urls(self) -> None:
        steps = [{"action": "click", "name": "Go"}]
        assert derive_base_url(steps) is None

    def test_ignores_non_http_urls(self) -> None:
        steps = [{"action": "open", "url": "ftp://example.com"}]
        assert derive_base_url(steps) is None


class TestBuildTaskText:
    """generated_task.txt content generation for guided playback."""

    def test_includes_open_line_with_base_url(self) -> None:
        text = build_task_text("My Automation", "https://example.com")
        assert text.startswith("Open https://example.com")
        assert "My Automation" in text
        assert text.endswith("\n")

    def test_omits_open_line_without_base_url(self) -> None:
        text = build_task_text("My Automation", None)
        assert not text.startswith("Open ")
        assert "My Automation" in text


# ---------------------------------------------------------------------------
# Unit tests — HTTP layer (upstream stubbed via monkeypatch)
# ---------------------------------------------------------------------------

class TestAuthEnforcement:
    """X-API-Key header enforcement on protected endpoints."""

    def test_automations_requires_api_key(self) -> None:
        resp = client.get("/api/automations")
        assert resp.status_code == 401

    def test_executions_requires_api_key(self) -> None:
        resp = client.get("/api/executions")
        assert resp.status_code == 401

    def test_run_requires_api_key(self) -> None:
        resp = client.post("/api/automations/run", json={"automation_id": 1})
        assert resp.status_code == 401

    def test_import_requires_api_key(self) -> None:
        files = {"file": ("recorded_steps.json", io.BytesIO(b"[]"), "application/json")}
        resp = client.post("/api/automations/import", files=files, data={"name": "X"})
        assert resp.status_code == 401


class TestHealthEndpoint:
    """Health endpoint always reports dashboard status plus dependency probes."""

    def test_health_shape(self) -> None:
        resp = client.get("/api/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["dashboard"] == "online"
        assert set(body.keys()) == {"dashboard", "api_server", "ai_server", "ollama"}
        assert body["api_server"] in ("online", "offline")


class TestProxyBehavior:
    """Proxy endpoints forward auth headers and surface upstream errors."""

    def test_list_automations_success(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def fake_get(url: str, **kwargs: Any) -> FakeResponse:
            assert kwargs["headers"]["X-API-Key"] == API_KEY
            return FakeResponse(200, [{"id": 1, "name": "Demo"}])

        monkeypatch.setattr(requests, "get", fake_get)
        resp = client.get("/api/automations", headers=AUTH_HEADERS)
        assert resp.status_code == 200
        assert resp.json() == [{"id": 1, "name": "Demo"}]

    def test_list_automations_upstream_error_propagates(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def fake_get(url: str, **kwargs: Any) -> FakeResponse:
            return FakeResponse(500, {"detail": "db down"})

        monkeypatch.setattr(requests, "get", fake_get)
        resp = client.get("/api/automations", headers=AUTH_HEADERS)
        assert resp.status_code == 500

    def test_list_automations_unreachable_upstream_gives_502(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def fake_get(url: str, **kwargs: Any) -> Any:
            raise requests.ConnectionError("refused")

        monkeypatch.setattr(requests, "get", fake_get)
        resp = client.get("/api/automations", headers=AUTH_HEADERS)
        assert resp.status_code == 502

    def test_login_forwards_credentials(self, monkeypatch: pytest.MonkeyPatch) -> None:
        captured: Dict[str, Any] = {}

        def fake_post(url: str, **kwargs: Any) -> FakeResponse:
            captured.update(kwargs.get("json") or {})
            return FakeResponse(200, {"access_token": "t", "token_type": "bearer", "api_key": "k"})

        monkeypatch.setattr(requests, "post", fake_post)
        resp = client.post("/api/auth/login", json={"username": "u", "password": "p"})
        assert resp.status_code == 200
        assert resp.json()["api_key"] == "k"
        assert captured == {"username": "u", "password": "p"}

    def test_login_failure_propagates_401(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def fake_post(url: str, **kwargs: Any) -> FakeResponse:
            return FakeResponse(401, {"detail": "Incorrect username or password"})

        monkeypatch.setattr(requests, "post", fake_post)
        resp = client.post("/api/auth/login", json={"username": "u", "password": "wrong"})
        assert resp.status_code == 401


class TestImportValidation:
    """Import endpoint rejects malformed uploads before touching the API server."""

    def test_rejects_invalid_json_file(self) -> None:
        files = {"file": ("recorded_steps.json", io.BytesIO(b"not json{"), "application/json")}
        resp = client.post(
            "/api/automations/import",
            files=files,
            data={"name": "Broken"},
            headers=AUTH_HEADERS,
        )
        assert resp.status_code == 422

    def test_rejects_steps_missing_action(self) -> None:
        payload = json.dumps([{"url": "https://example.com"}]).encode()
        files = {"file": ("recorded_steps.json", io.BytesIO(payload), "application/json")}
        resp = client.post(
            "/api/automations/import",
            files=files,
            data={"name": "Broken"},
            headers=AUTH_HEADERS,
        )
        assert resp.status_code == 422

    def test_import_success_calls_api_server(self, monkeypatch: pytest.MonkeyPatch) -> None:
        captured: Dict[str, Any] = {}

        def fake_post(url: str, **kwargs: Any) -> FakeResponse:
            captured["url"] = url
            captured["json"] = kwargs.get("json")
            return FakeResponse(201, {"id": 42})

        monkeypatch.setattr(requests, "post", fake_post)
        payload = json.dumps(SAMPLE_STEPS).encode()
        files = {"file": ("recorded_steps.json", io.BytesIO(payload), "application/json")}
        resp = client.post(
            "/api/automations/import",
            files=files,
            data={"name": "QA Import", "description": "from pytest"},
            headers=AUTH_HEADERS,
        )
        assert resp.status_code == 201
        body = resp.json()
        assert body["automation_id"] == 42
        assert body["step_count"] == len(SAMPLE_STEPS)
        assert body["base_url"] == "https://example.com/"
        assert captured["json"]["name"] == "QA Import"
        assert captured["json"]["base_url"] == "https://example.com/"


class TestRunEndpoint:
    """Run endpoint orchestration (subprocess spawn stubbed out)."""

    def test_run_unknown_automation_propagates_404(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def fake_get(url: str, **kwargs: Any) -> FakeResponse:
            return FakeResponse(404, {"detail": "Automation not found"})

        monkeypatch.setattr(requests, "get", fake_get)
        resp = client.post("/api/automations/run", json={"automation_id": 99999}, headers=AUTH_HEADERS)
        assert resp.status_code == 404

    def test_run_empty_steps_gives_422(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def fake_get(url: str, **kwargs: Any) -> FakeResponse:
            return FakeResponse(200, {"automation_id": 5, "steps": [], "base_url": None})

        monkeypatch.setattr(requests, "get", fake_get)
        resp = client.post("/api/automations/run", json={"automation_id": 5}, headers=AUTH_HEADERS)
        assert resp.status_code == 422

    def test_run_success_spawns_playback(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
        spawned: Dict[str, Any] = {}

        def fake_get(url: str, **kwargs: Any) -> FakeResponse:
            if url.endswith("/steps"):
                return FakeResponse(200, {
                    "automation_id": 7,
                    "steps": SAMPLE_STEPS,
                    "base_url": "https://example.com/",
                })
            return FakeResponse(200, {"id": 7, "name": "QA Run", "base_url": "https://example.com/"})

        def fake_post(url: str, **kwargs: Any) -> FakeResponse:
            if url.endswith("/execute"):
                return FakeResponse(201, {"id": 1001})
            return FakeResponse(201, {})

        class FakeRun:
            run_id = 3
            process = type("P", (), {"pid": 4321})()

        def fake_spawn(**kwargs: Any) -> FakeRun:
            spawned.update(kwargs)
            return FakeRun()

        monkeypatch.setattr(requests, "get", fake_get)
        monkeypatch.setattr(requests, "post", fake_post)
        monkeypatch.setattr(dashboard_server.process_manager, "spawn", fake_spawn)
        # Redirect playback file writes into a temp client dir
        monkeypatch.setattr(dashboard_server, "CLIENT_DIR", tmp_path)
        (tmp_path / dashboard_server.PLAYBACK_SCRIPT).write_text("# stub", encoding="utf-8")

        resp = client.post("/api/automations/run", json={"automation_id": 7}, headers=AUTH_HEADERS)
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "started"
        assert body["execution_id"] == 1001
        assert body["step_count"] == len(SAMPLE_STEPS)

        # Playback files were generated for the client
        written_steps = json.loads((tmp_path / "recorded_steps.json").read_text(encoding="utf-8"))
        assert written_steps == SAMPLE_STEPS
        task_text = (tmp_path / "generated_task.txt").read_text(encoding="utf-8")
        assert "Open https://example.com/" in task_text

        # Subprocess spawn received execution context via env
        assert spawned["execution_id"] == 1001
        assert spawned["env"]["WEBAI_EXECUTION_ID"] == "1001"
        assert spawned["env"]["WEBAI_API_KEY"] == API_KEY


class TestAutonomousEndpoint:
    """Autonomous AI prompt execution endpoint, RBAC, and Cloud Run container readiness."""

    def test_autonomous_requires_api_key(self) -> None:
        resp = client.post("/api/automations/autonomous", json={"task": "Search flights"})
        assert resp.status_code == 401

    def test_autonomous_blocks_operator_with_403(self) -> None:
        resp = client.post(
            "/api/automations/autonomous",
            json={"task": "Search flights"},
            headers={**AUTH_HEADERS, "X-User-Role": "OPERATOR"},
        )
        assert resp.status_code == 403

    def test_autonomous_rejects_blank_task(self) -> None:
        resp = client.post(
            "/api/automations/autonomous",
            json={"task": "   "},
            headers={**AUTH_HEADERS, "X-User-Role": "DEVELOPER"},
        )
        assert resp.status_code == 422

    @pytest.mark.parametrize("role", ["DEVELOPER", "ADMIN"])
    def test_autonomous_spawns_runner_for_developer_and_admin(
        self,
        role: str,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Any,
    ) -> None:
        spawned: Dict[str, Any] = {}

        def fake_post(url: str, **kwargs: Any) -> FakeResponse:
            return FakeResponse(404, {"detail": "Automation not found"})

        class FakeRun:
            run_id = 12
            process = type("P", (), {"pid": 9876})()

        def fake_spawn(**kwargs: Any) -> FakeRun:
            spawned.update(kwargs)
            return FakeRun()

        monkeypatch.setattr(requests, "post", fake_post)
        monkeypatch.setattr(dashboard_server.process_manager, "spawn", fake_spawn)
        monkeypatch.setattr(dashboard_server, "CLIENT_DIR", tmp_path)

        resp = client.post(
            "/api/automations/autonomous",
            json={
                "task": "Find top laptops under 50000",
                "start_url": "https://example.com/shop",
                "save_as_skill": "Daily Price Check",
            },
            headers={**AUTH_HEADERS, "X-User-Role": role},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "started"
        assert body["run_id"] == 12
        assert body["execution_id"] is None
        assert "Autonomous AI execution started" in body["message"]

        generated_task = (tmp_path / "generated_task.txt").read_text(encoding="utf-8")
        assert generated_task.startswith("Open https://example.com/shop\n")
        assert "Find top laptops under 50000" in generated_task

        assert spawned["script"] == "run_autonomous.py"
        assert spawned["env"]["TOKEN"]
        assert spawned["env"]["WEBAI_API_KEY"] == API_KEY
        assert spawned["env"]["WEBAI_SAVE_SKILL_NAME"] == "Daily Price Check"
        assert spawned["env"]["WEBAI_RECORDING_MODE"] in {"off", "failed_only", "all_jobs", "screenshot_only"}
        assert int(spawned["env"]["WEBAI_RETENTION_DAYS"]) >= 1
        assert spawned["env"]["WEBAI_RUN_ID"].isdigit()

    def test_local_server_dockerfile_includes_runners_chromium_and_token(self) -> None:
        repo_root = dashboard_server.REPO_ROOT
        dockerfile_text = (repo_root / "webai_local_server" / "Dockerfile").read_text(encoding="utf-8")
        for runner in (
            "run_autonomous.py",
            "run_from_task_txt_guided.py",
            "run_skill.py",
            "dash_synthesize.py",
        ):
            assert runner in dockerfile_text
        assert "playwright install --with-deps chromium" in dockerfile_text
        assert "TOKEN=cloud-session-token" in dockerfile_text
        assert "WEBAI_HEADLESS=true" in dockerfile_text

    def test_run_autonomous_supports_non_interactive_skill_save(self) -> None:
        repo_root = dashboard_server.REPO_ROOT
        src = (repo_root / "webai_playwright_python" / "run_autonomous.py").read_text(encoding="utf-8")
        assert "WEBAI_SAVE_SKILL_NAME" in src

    def test_dashboard_ui_contains_autonomous_prompt_modal(self) -> None:
        static_dir = dashboard_server.STATIC_DIR
        index_html = (static_dir / "index.html").read_text(encoding="utf-8")
        app_js = (static_dir / "app.js").read_text(encoding="utf-8")
        assert "autonomousBtn" in index_html
        assert "autonomousModal" in index_html
        assert "autonomousStartUrl" in index_html
        assert "autonomousTaskText" in index_html
        assert "autonomousSkillName" in index_html
        assert "/api/automations/autonomous" in app_js


class TestOrchestratorJobRecording:
    """TDVC suite for Playwright video/screenshot recording & retention pruning."""

    def test_api_default_settings_include_recording_and_retention(self) -> None:
        crud_path = dashboard_server.REPO_ROOT / "webai_api_server" / "crud.py"
        src = crud_path.read_text(encoding="utf-8")
        assert '"job_recording_mode"' in src
        assert '"failed_only"' in src
        assert '"recording_retention_days"' in src

    def test_create_recorded_context_respects_mode(self, tmp_path: Any) -> None:
        import asyncio
        from webai_playwright.job_recorder import create_recorded_context

        calls: List[Dict[str, Any]] = []

        class FakeBrowser:
            async def new_context(self, **kwargs: Any) -> Dict[str, Any]:
                calls.append(kwargs)
                return kwargs

        asyncio.run(create_recorded_context(FakeBrowser(), "off", client_dir=tmp_path))
        asyncio.run(create_recorded_context(FakeBrowser(), "screenshot_only", client_dir=tmp_path))
        asyncio.run(create_recorded_context(FakeBrowser(), "failed_only", client_dir=tmp_path))
        asyncio.run(create_recorded_context(FakeBrowser(), "all_jobs", client_dir=tmp_path))

        assert calls[0] == {}
        assert calls[1] == {}
        assert "record_video_dir" in calls[2]
        assert calls[2]["record_video_size"] == {"width": 1280, "height": 720}
        assert "record_video_dir" in calls[3]

    def test_finalize_failed_only_deletes_on_success_and_saves_on_failure(self, tmp_path: Any) -> None:
        import asyncio
        from pathlib import Path
        from webai_playwright.job_recorder import finalize_job_recording

        class FakeVideo:
            def __init__(self, path: Path) -> None:
                self._path = path

            async def path(self) -> str:
                return str(self._path)

        class FakePage:
            def __init__(self, vpath: Optional[Path]) -> None:
                self.video = FakeVideo(vpath) if vpath else None

            async def screenshot(self, path: str, **kwargs: Any) -> None:
                Path(path).write_bytes(b"FAKEPNG")

        class FakeContext:
            async def close(self) -> None:
                return None

        # Case 1: failed_only + success=True deletes temp video
        tmp_vid_ok = tmp_path / "tmp_ok.webm"
        tmp_vid_ok.write_bytes(b"WEBM_OK")
        asyncio.run(
            finalize_job_recording(
                FakeContext(),
                FakePage(tmp_vid_ok),
                recording_mode="failed_only",
                run_id=101,
                execution_id=11,
                success=True,
                client_dir=tmp_path,
            )
        )
        assert not tmp_vid_ok.exists()
        assert not (tmp_path / "recordings" / "run_101.webm").exists()

        # Case 2: failed_only + success=False moves to recordings/run_102.webm & mirrors GCS
        tmp_vid_fail = tmp_path / "tmp_fail.webm"
        tmp_vid_fail.write_bytes(b"WEBM_FAIL")
        uploaded: List[Any] = []

        class FakeStorage:
            backend = "gcs"

            def save_bytes(self, rel: str, content: bytes, content_type: str = "") -> str:
                uploaded.append((rel, content, content_type))
                return f"gs://bucket/{rel}"

            def list_objects_with_mtime(self, prefix: str = "") -> List[Any]:
                return []

        asyncio.run(
            finalize_job_recording(
                FakeContext(),
                FakePage(tmp_vid_fail),
                recording_mode="failed_only",
                run_id=102,
                execution_id=12,
                success=False,
                storage_adapter=FakeStorage(),
                client_dir=tmp_path,
            )
        )
        saved_webm = tmp_path / "recordings" / "run_102.webm"
        assert saved_webm.exists()
        assert saved_webm.read_bytes() == b"WEBM_FAIL"
        assert ("recordings/run_102.webm", b"WEBM_FAIL", "video/webm") in uploaded

        # Case 3: screenshot_only + success=False writes run_103.png
        asyncio.run(
            finalize_job_recording(
                FakeContext(),
                FakePage(None),
                recording_mode="screenshot_only",
                run_id=103,
                execution_id=13,
                success=False,
                client_dir=tmp_path,
            )
        )
        assert (tmp_path / "recordings" / "run_103.png").read_bytes() == b"FAKEPNG"

    def test_prune_expired_recordings_and_save_output(self, tmp_path: Any) -> None:
        import time
        from datetime import datetime, timezone, timedelta
        from webai_playwright.job_recorder import prune_expired_recordings, save_job_output

        rec_dir = tmp_path / "recordings"
        rec_dir.mkdir(parents=True)
        old_file = rec_dir / "run_1.webm"
        fresh_file = rec_dir / "run_2.webm"
        old_file.write_bytes(b"OLD")
        fresh_file.write_bytes(b"NEW")

        old_ts = time.time() - (10 * 86400)
        os.utime(old_file, (old_ts, old_ts))

        deleted_gcs: List[str] = []

        class FakeGCSStorage:
            backend = "gcs"

            def list_objects_with_mtime(self, prefix: str = "") -> List[Any]:
                return [
                    ("recordings/run_1.webm", datetime.now(timezone.utc) - timedelta(days=10)),
                    ("recordings/run_2.webm", datetime.now(timezone.utc) - timedelta(days=1)),
                ]

            def delete_file(self, rel: str) -> bool:
                deleted_gcs.append(rel)
                return True

            def save_json(self, rel: str, data: Any) -> str:
                return f"gs://bucket/{rel}"

        removed = prune_expired_recordings(tmp_path, retention_days=7, storage_adapter=FakeGCSStorage())
        assert removed >= 1
        assert not old_file.exists()
        assert fresh_file.exists()
        assert deleted_gcs == ["recordings/run_1.webm"]

        save_job_output(tmp_path, run_id=2, result={"success": True}, extracted_data=[{"a": 1}], storage_adapter=FakeGCSStorage())
        out_json = json.loads((rec_dir / "run_2_output.json").read_text(encoding="utf-8"))
        assert out_json["result"]["success"] is True
        assert out_json["extracted_data"] == [{"a": 1}]


class TestOrchestratorLiveTimelineStopAndMedia:
    """TDVC suite for process log capture, live timeline, stop control, and media streaming."""

    def test_process_manager_captures_offset_logs_and_stops_cleanly(self, tmp_path: Any) -> None:
        import sys
        import time
        from pathlib import Path
        from webai_dashboard.process_manager import PlaybackProcessManager

        script = tmp_path / "emit_lines.py"
        script.write_text(
            "import os, time, sys\n"
            "print(f\"step 1 started run_id={os.environ.get('WEBAI_RUN_ID')}\", flush=True)\n"
            "time.sleep(2)\n"
            "print('step 2 finished', flush=True)\n",
            encoding="utf-8",
        )
        mgr = PlaybackProcessManager()
        run = mgr.spawn(
            automation_id=0,
            execution_id=None,
            python_exe=Path(sys.executable),
            script=str(script),
            cwd=tmp_path,
            env=os.environ.copy(),
            api_url="http://localhost:8000",
            api_key="test-key",
        )
        # Wait briefly for line 1
        deadline = time.time() + 3.0
        while time.time() < deadline and not list(run.logs):
            time.sleep(0.05)

        logs = list(run.logs)
        assert logs, "Expected stdout line captured into run.logs"
        assert "offset_sec" in logs[0]
        assert f"step 1 started run_id={run.run_id}" in logs[0]["text"]
        assert run.to_dict()["env_run_id"] == str(run.run_id)

        stopped = mgr.stop_run(run.run_id)
        assert stopped is not None
        assert stopped.stop_requested is True
        assert stopped.status in {"stopped", "failed"}

    def test_live_stop_and_media_endpoints(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
        from webai_dashboard.process_manager import PlaybackRun

        rec_dir = tmp_path / "recordings"
        rec_dir.mkdir(parents=True)
        (rec_dir / "run_42.webm").write_bytes(b"0123456789")
        (rec_dir / "run_42_output.json").write_text(
            json.dumps({"result": {"success": True}, "extracted_data": [{"col": "val"}]}),
            encoding="utf-8",
        )

        class FakeProc:
            pid = 5555
            returncode: Optional[int] = None

            def poll(self) -> Optional[int]:
                return self.returncode

            def terminate(self) -> None:
                self.returncode = -15

            def wait(self, timeout: Optional[float] = None) -> int:
                self.returncode = -15
                return -15

        fake_run = PlaybackRun(run_id=42, automation_id=5, execution_id=77, process=FakeProc())  # type: ignore[arg-type]
        fake_run.append_log("Navigating to https://example.com", level="INFO")

        monkeypatch.setattr(dashboard_server, "CLIENT_DIR", tmp_path)
        monkeypatch.setattr(dashboard_server.process_manager, "get_run", lambda rid: fake_run if rid == 42 else None)
        monkeypatch.setattr(
            dashboard_server.process_manager,
            "stop_run",
            lambda rid: (fake_run.process.terminate() or setattr(fake_run, "stop_requested", True) or fake_run) if rid == 42 else None,
        )

        live_resp = client.get("/api/runs/42/live", headers=AUTH_HEADERS)
        assert live_resp.status_code == 200
        live = live_resp.json()
        assert live["has_media"] is True
        assert live["media_type"] == "video"
        assert live["output_data"]["extracted_data"] == [{"col": "val"}]
        assert len(live["logs"]) == 1
        assert "offset_sec" in live["logs"][0]

        # OPERATOR blocked on stop, DEVELOPER allowed
        assert client.post("/api/runs/42/stop", headers={**AUTH_HEADERS, "X-User-Role": "OPERATOR"}).status_code == 403
        stop_resp = client.post("/api/runs/42/stop", headers={**AUTH_HEADERS, "X-User-Role": "DEVELOPER"})
        assert stop_resp.status_code == 200
        assert stop_resp.json()["status"] in {"stopped", "failed"}

        # Full media & Range request
        media_resp = client.get("/api/runs/42/media", headers=AUTH_HEADERS)
        assert media_resp.status_code == 200
        assert media_resp.headers["content-type"].startswith("video/webm")
        assert media_resp.content == b"0123456789"

        range_resp = client.get("/api/runs/42/media", headers={**AUTH_HEADERS, "Range": "bytes=2-5"})
        assert range_resp.status_code == 206
        assert range_resp.content == b"2345"


class TestOrchestratorSchedulesAndUi:
    """TDVC suite for /api/schedules CRUD proxies and Orchestrator UI contracts."""

    def test_schedules_proxy_endpoints_and_rbac(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            requests,
            "get",
            lambda url, **kw: FakeResponse(200, [{"id": 1, "automation_id": 2, "cron_expression": "0 9 * * 1-5", "is_active": True}]),
        )
        monkeypatch.setattr(
            requests,
            "post",
            lambda url, **kw: FakeResponse(201, {"id": 1, "automation_id": 2, "cron_expression": "0 9 * * 1-5", "is_active": True}),
        )
        monkeypatch.setattr(
            requests,
            "patch",
            lambda url, **kw: FakeResponse(200, {"id": 1, "automation_id": 2, "cron_expression": "0 9 * * 1-5", "is_active": False}),
        )
        monkeypatch.setattr(
            requests,
            "delete",
            lambda url, **kw: FakeResponse(200, {"deleted": True, "id": 1}),
        )

        assert client.get("/api/schedules", headers={**AUTH_HEADERS, "X-User-Role": "OPERATOR"}).status_code == 200
        assert client.post("/api/schedules", json={"automation_id": 2, "cron_expression": "0 9 * * 1-5"}, headers={**AUTH_HEADERS, "X-User-Role": "OPERATOR"}).status_code == 403
        assert client.post("/api/schedules", json={"automation_id": 2, "cron_expression": "0 9 * * 1-5"}, headers={**AUTH_HEADERS, "X-User-Role": "DEVELOPER"}).status_code == 201
        assert client.patch("/api/schedules/1", json={"is_active": False}, headers={**AUTH_HEADERS, "X-User-Role": "DEVELOPER"}).status_code == 200
        assert client.delete("/api/schedules/1", headers={**AUTH_HEADERS, "X-User-Role": "DEVELOPER"}).status_code == 200

    def test_dashboard_ui_contains_timeline_triggers_and_recording_settings(self) -> None:
        static_dir = dashboard_server.STATIC_DIR
        index_html = (static_dir / "index.html").read_text(encoding="utf-8")
        app_js = (static_dir / "app.js").read_text(encoding="utf-8")

        for element_id in (
            "settingJobRecordingMode",
            "settingRecordingRetentionDays",
            "videoTimelineModal",
            "schedulesSection",
            "scheduleForm",
            "schedulesBody",
        ):
            assert element_id in index_html

        for token in (
            "/api/schedules",
            "/api/runs/",
            "currentTime",
            "offset_sec",
            "job_recording_mode",
            "recording_retention_days",
        ):
            assert token in app_js


class TestCloudRunExecutionFixes:
    """TDVC suite verifying Cloud Run WebSocket/LLM host resolution and failure exit codes."""

    def test_cloudrun_ws_and_llm_host_resolution(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
        import asyncio
        import importlib
        import webai_playwright.config as cfg
        import webai_playwright.websocket_client as ws_client
        from webai_local_server import vision_llm_router

        monkeypatch.chdir(tmp_path)  # Ensure no local webai.config.json shadows Cloud Run env
        for var in ("WEBSOCKET_HOST", "WEBSOCKET_PROTOCOL", "WEBAI_WS_URL", "VISION_PROVIDER", "LLM_PROVIDER", "KIMI_API_KEY", "MOONSHOT_API_KEY", "OPENAI_API_KEY"):
            monkeypatch.delenv(var, raising=False)

        monkeypatch.setenv("AI_SERVER_HOST", "127.0.0.1")
        monkeypatch.setenv("AI_SERVER_PORT", "8765")
        monkeypatch.setenv("TOKEN", "cloud-session-token")
        monkeypatch.setenv("GEMINI_API_KEY", "gem-test-key")

        cfg._CONFIG_CACHE = None
        importlib.reload(cfg)
        resolved_ws = cfg.websocket_url()
        assert resolved_ws == "ws://127.0.0.1:8765/api?key=cloud-session-token"
        assert "devai.us-east-1" not in resolved_ws

        fallback = vision_llm_router._env_fallback_settings()
        assert fallback["vision_provider"] == "gemini"

        # Socket/DNS error on connect must include sanitized URL without leaking raw key
        async def failing_connect(*args: Any, **kwargs: Any) -> Any:
            raise OSError(-2, "Name or service not known")

        importlib.reload(ws_client)
        ws_client._ws = None
        monkeypatch.setattr(ws_client.websockets, "connect", failing_connect)
        with pytest.raises(ConnectionError) as exc_info:
            asyncio.run(ws_client.get_ws())
        err_msg = str(exc_info.value)
        assert "ws://127.0.0.1:8765/api" in err_msg
        assert "cloud-session-token" not in err_msg

    def test_run_autonomous_exits_nonzero_on_failure(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
        import asyncio
        import sys
        import run_autonomous
        import webai_playwright  # noqa: F401
        ai_mod = sys.modules["webai_playwright.ai"]
        import webai_playwright.job_recorder as job_rec
        import webai_playwright.skill_executor as skill_exec
        import webai_playwright.storage_adapter as storage_mod
        import playwright.async_api as pw_async

        task_file = tmp_path / "generated_task.txt"
        task_file.write_text("Open https://example.com\nClick Login\n", encoding="utf-8")

        events: List[str] = []

        class FakePage:
            __extracted_data__ = [{"k": "v"}]

            async def goto(self, *args: Any, **kwargs: Any) -> None:
                return None

        class FakeBrowser:
            async def close(self) -> None:
                events.append("browser_closed")

        class FakeChromium:
            async def launch(self, **kwargs: Any) -> FakeBrowser:
                return FakeBrowser()

        class FakePlaywrightCM:
            chromium = FakeChromium()

            async def __aenter__(self) -> "FakePlaywrightCM":
                return self

            async def __aexit__(self, *args: Any) -> None:
                return None

        monkeypatch.setattr(run_autonomous, "CLIENT_DIR", tmp_path)
        monkeypatch.setattr(run_autonomous, "_resolve_task_file", lambda: task_file)
        monkeypatch.setattr(pw_async, "async_playwright", lambda: FakePlaywrightCM())
        monkeypatch.setattr(skill_exec, "resolve_headless_mode", lambda: True)
        monkeypatch.setattr(storage_mod, "get_storage_adapter", lambda **kw: storage_mod.StorageAdapter(backend="local", local_base_dir=tmp_path))

        async def fake_create_ctx(*args: Any, **kwargs: Any) -> Any:
            return type("Ctx", (), {"new_page": staticmethod(lambda: asyncio.sleep(0, result=FakePage()))})()

        monkeypatch.setattr(job_rec, "create_recorded_context", fake_create_ctx)
        monkeypatch.setattr(job_rec, "save_job_output", lambda **kw: events.append(f"saved_output:{kw.get('result', {}).get('success')}"))

        async def fake_finalize(**kw: Any) -> None:
            events.append(f"finalized:success={kw.get('success')}")

        monkeypatch.setattr(job_rec, "finalize_job_recording", fake_finalize)

        async def failing_ai(*args: Any, **kwargs: Any) -> Dict[str, Any]:
            return {"success": False, "error": "Simulated failure"}

        monkeypatch.setattr(ai_mod, "ai", failing_ai)

        with pytest.raises(SystemExit) as sys_exit:
            asyncio.run(run_autonomous.main())

        assert sys_exit.value.code == 1
        assert "saved_output:False" in events
        assert "finalized:success=False" in events


class TestLiveStreamOpenRouterAndDiagnostics:
    """TDVC suite for OpenRouter Kimi routing, live MJPEG streaming, and failure tracebacks."""

    def test_kimi_client_openrouter_autodetect_and_forwarding(self, monkeypatch: pytest.MonkeyPatch) -> None:
        import asyncio
        from webai_local_server import kimi_client, vision_llm_router

        captured: Dict[str, Any] = {}

        class FakeAsyncResp:
            status_code = 200
            text = "{}"

            def raise_for_status(self) -> None:
                return None

            def json(self) -> Dict[str, Any]:
                return {"choices": [{"message": {"role": "assistant", "content": '[{"action":"done"}]'}}]}

        class FakeAsyncClient:
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                pass

            async def __aenter__(self) -> "FakeAsyncClient":
                return self

            async def __aexit__(self, *args: Any) -> None:
                return None

            async def post(self, url: str, headers: Optional[Dict[str, str]] = None, json: Any = None) -> FakeAsyncResp:
                captured["url"] = url
                captured["headers"] = headers or {}
                captured["json"] = json
                return FakeAsyncResp()

        monkeypatch.setenv("KIMI_API_KEY", "sk-or-v1-test-openrouter-key")
        monkeypatch.delenv("KIMI_BASE_URL", raising=False)
        monkeypatch.delenv("KIMI_MODEL", raising=False)
        monkeypatch.setattr(kimi_client.httpx, "AsyncClient", FakeAsyncClient)

        out = asyncio.run(
            vision_llm_router.vision_plan_chat(
                "sys",
                "user",
                settings={"vision_provider": "kimi_k3", "vision_model": "kimi-k3", "llm_temperature": "0.15"},
            )
        )
        assert "done" in out
        assert captured["url"] == "https://openrouter.ai/api/v1/chat/completions"
        assert captured["json"]["model"] == "moonshotai/kimi-k2.5"
        assert captured["json"]["temperature"] == 0.15
        assert captured["headers"].get("X-Title") == "WebAI Automation"
        assert "HTTP-Referer" in captured["headers"]

    def test_live_screencast_writes_frame_and_stream_mjpg_serves_multipart(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Any,
    ) -> None:
        import asyncio
        import base64
        from webai_playwright.live_screencast import start_live_screencast
        from webai_dashboard.process_manager import PlaybackRun

        handlers: Dict[str, Any] = {}
        cdp_calls: List[str] = []

        class FakeCDP:
            def on(self, event: str, fn: Any) -> None:
                handlers[event] = fn

            async def send(self, method: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
                cdp_calls.append(method)
                return {}

        class FakeCtx:
            async def new_cdp_session(self, page: Any) -> FakeCDP:
                return FakeCDP()

        class FakePage:
            context = FakeCtx()

        async def _exercise() -> None:
            sc = await start_live_screencast(FakePage(), run_id=88, client_dir=tmp_path)
            assert "Page.startScreencast" in cdp_calls
            b64_jpg = base64.b64encode(b"\xff\xd8\xff\xe0FAKEJPEG").decode("ascii")
            handlers["Page.screencastFrame"]({"data": b64_jpg, "sessionId": 1})
            await asyncio.sleep(0.05)
            live_jpg = tmp_path / "recordings" / "run_88_live.jpg"
            assert live_jpg.exists()
            assert live_jpg.read_bytes().startswith(b"\xff\xd8\xff\xe0")
            await sc.stop()
            assert "Page.stopScreencast" in cdp_calls
            assert not live_jpg.exists()

        asyncio.run(_exercise())

        # Now verify GET /api/runs/{run_id}/stream.mjpg emits boundary frames
        rec_dir = tmp_path / "recordings"
        rec_dir.mkdir(parents=True, exist_ok=True)
        (rec_dir / "run_88_live.jpg").write_bytes(b"\xff\xd8\xff\xe0LIVEFRAME")

        class FakeProc:
            pid = 777
            polls = 0

            def poll(self) -> Optional[int]:
                FakeProc.polls += 1
                # Emit as running for first two checks, then exited so stream ends cleanly in TestClient
                return None if FakeProc.polls <= 2 else 0

        fake_run = PlaybackRun(run_id=88, automation_id=0, execution_id=None, process=FakeProc())  # type: ignore[arg-type]
        monkeypatch.setattr(dashboard_server, "CLIENT_DIR", tmp_path)
        monkeypatch.setattr(dashboard_server.process_manager, "get_run", lambda rid: fake_run if rid == 88 else None)

        resp = client.get("/api/runs/88/stream.mjpg", headers=AUTH_HEADERS)
        assert resp.status_code == 200
        assert "multipart/x-mixed-replace" in resp.headers["content-type"]
        assert b"--frame" in resp.content
        assert b"Content-Type: image/jpeg" in resp.content
        assert b"LIVEFRAME" in resp.content

    def test_failure_traceback_and_screenshot_diagnostics(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Any,
    ) -> None:
        import asyncio
        import sys
        import run_autonomous
        import webai_playwright  # noqa: F401
        ai_mod = sys.modules["webai_playwright.ai"]
        import webai_playwright.job_recorder as job_rec
        import webai_playwright.skill_executor as skill_exec
        import webai_playwright.storage_adapter as storage_mod
        import playwright.async_api as pw_async

        task_file = tmp_path / "generated_task.txt"
        # Fixture uses a non-auth task: private/auth-marked tasks disable failure
        # diagnostics per Decision 45 (is_private -> recording_mode="off").
        task_file.write_text("Open https://example.com\nClick Get Started\n", encoding="utf-8")
        monkeypatch.setenv("WEBAI_RUN_ID", "99")
        monkeypatch.setenv("WEBAI_RECORDING_MODE", "failed_only")

        captured_screens: List[str] = []

        class FakePage:
            __extracted_data__ = None
            video = None

            async def goto(self, *args: Any, **kwargs: Any) -> None:
                return None

            async def screenshot(self, path: str, **kwargs: Any) -> None:
                captured_screens.append(path)
                from pathlib import Path
                Path(path).write_bytes(b"ERRPNG")

        class FakeCtx:
            async def new_page(self) -> FakePage:
                return FakePage()

            async def close(self) -> None:
                return None

        class FakeBrowser:
            async def close(self) -> None:
                return None

        class FakeChromium:
            async def launch(self, **kwargs: Any) -> FakeBrowser:
                return FakeBrowser()

        class FakePlaywrightCM:
            chromium = FakeChromium()

            async def __aenter__(self) -> "FakePlaywrightCM":
                return self

            async def __aexit__(self, *args: Any) -> None:
                return None

        monkeypatch.setattr(run_autonomous, "CLIENT_DIR", tmp_path)
        monkeypatch.setattr(run_autonomous, "_resolve_task_file", lambda: task_file)
        monkeypatch.setattr(pw_async, "async_playwright", lambda: FakePlaywrightCM())
        monkeypatch.setattr(skill_exec, "resolve_headless_mode", lambda: True)
        monkeypatch.setattr(storage_mod, "get_storage_adapter", lambda **kw: storage_mod.StorageAdapter(backend="local", local_base_dir=tmp_path))

        async def fake_create_ctx(*args: Any, **kwargs: Any) -> FakeCtx:
            return FakeCtx()

        monkeypatch.setattr(job_rec, "create_recorded_context", fake_create_ctx)

        async def exploding_ai(*args: Any, **kwargs: Any) -> Dict[str, Any]:
            raise RuntimeError("Boom during planning")

        monkeypatch.setattr(ai_mod, "ai", exploding_ai)

        with pytest.raises(SystemExit) as sys_exit:
            asyncio.run(run_autonomous.main())

        assert sys_exit.value.code == 1
        out_file = tmp_path / "recordings" / "run_99_output.json"
        assert out_file.exists()
        payload = json.loads(out_file.read_text(encoding="utf-8"))
        assert "RuntimeError: Boom during planning" in (payload.get("error_traceback") or "")
        assert (tmp_path / "recordings" / "run_99.png").exists()
        assert captured_screens

        # UI contains live MJPEG stream element & LIVE badge
        static_dir = dashboard_server.STATIC_DIR
        index_html = (static_dir / "index.html").read_text(encoding="utf-8")
        app_js = (static_dir / "app.js").read_text(encoding="utf-8")
        assert "timelineStream" in index_html
        assert "timelineLiveBadge" in index_html
        assert "stream.mjpg" in app_js


class TestExportPersistenceAndDownload:
    """TDVC suite for GCS export artifact persistence and dashboard download endpoint."""

    def test_collect_and_persist_exports_mirrors_to_gcs_and_output_json(self, tmp_path: Any) -> None:
        import time
        from webai_playwright.job_recorder import collect_and_persist_exports, save_job_output

        # Excluded files created after run start must be ignored
        (tmp_path / "generated_task.txt").write_text("Open https://example.com", encoding="utf-8")
        (tmp_path / "requirements.txt").write_text("playwright\n", encoding="utf-8")
        (tmp_path / "recorded_steps.json").write_text("[]", encoding="utf-8")

        # Older export from a previous run must be ignored
        stale = tmp_path / "old_report.xlsx"
        stale.write_bytes(b"STALE")
        old_ts = time.time() - 600
        os.utime(stale, (old_ts, old_ts))

        run_start_ts = time.time() - 1.0
        time.sleep(0.05)
        exported = tmp_path / "extracted_data.xlsx"
        exported.write_bytes(b"PK\x03\x04EXCELBYTES")

        gcs_uploads: List[Any] = []

        class FakeGCSStorage:
            backend = "gcs"

            def save_bytes(self, rel: str, content: bytes, content_type: str = "") -> str:
                gcs_uploads.append((rel, content, content_type))
                return f"gs://webai-enterprise-artifacts-demo/{rel}"

            def save_json(self, rel: str, data: Any) -> str:
                gcs_uploads.append((rel, data, "application/json"))
                return f"gs://webai-enterprise-artifacts-demo/{rel}"

        meta = collect_and_persist_exports(
            client_dir=tmp_path,
            run_id=55,
            run_start_ts=run_start_ts,
            storage_adapter=FakeGCSStorage(),
        )
        assert meta is not None
        assert meta["filename"] == "extracted_data.xlsx"
        assert meta["rel_path"] == "recordings/run_55_export.xlsx"
        assert meta["content_type"] == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        assert meta["size_bytes"] == len(b"PK\x03\x04EXCELBYTES")

        local_mirror = tmp_path / "recordings" / "run_55_export.xlsx"
        assert local_mirror.read_bytes() == b"PK\x03\x04EXCELBYTES"
        assert (
            "recordings/run_55_export.xlsx",
            b"PK\x03\x04EXCELBYTES",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ) in gcs_uploads

        save_job_output(
            client_dir=tmp_path,
            run_id=55,
            result={"success": True},
            extracted_data=[{"course": "AI"}],
            storage_adapter=FakeGCSStorage(),
            export_file=meta,
        )
        out_json = json.loads((tmp_path / "recordings" / "run_55_output.json").read_text(encoding="utf-8"))
        assert out_json["export_file"]["rel_path"] == "recordings/run_55_export.xlsx"
        assert out_json["export_file"]["filename"] == "extracted_data.xlsx"

    def test_run_export_endpoint_and_live_metadata_with_gcs_fallback(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Any,
    ) -> None:
        from webai_dashboard.process_manager import PlaybackRun

        class FakeProc:
            pid = 9001

            def poll(self) -> Optional[int]:
                return 0

        fake_run = PlaybackRun(run_id=56, automation_id=0, execution_id=None, process=FakeProc())  # type: ignore[arg-type]

        # Simulate Cloud Run restart where local disk is empty and artifacts exist only in GCS
        gcs_objects = {
            "recordings/run_56_output.json": json.dumps({
                "run_id": 56,
                "result": {"success": True},
                "extracted_data": [{"col": "val"}],
                "export_file": {
                    "filename": "sastra_report.docx",
                    "rel_path": "recordings/run_56_export.docx",
                    "content_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    "size_bytes": 11,
                },
            }).encode("utf-8"),
            "recordings/run_56_export.docx": b"DOCXCONTENT",
        }

        class FakeStorage:
            backend = "gcs"

            def load_bytes(self, rel_path: str) -> bytes:
                if rel_path not in gcs_objects:
                    raise FileNotFoundError(rel_path)
                return gcs_objects[rel_path]

        monkeypatch.setattr(dashboard_server, "CLIENT_DIR", tmp_path)
        monkeypatch.setattr(dashboard_server, "_get_dashboard_storage", lambda: FakeStorage())
        monkeypatch.setattr(dashboard_server.process_manager, "get_run", lambda rid: fake_run if rid == 56 else None)

        live_resp = client.get("/api/runs/56/live", headers=AUTH_HEADERS)
        assert live_resp.status_code == 200
        live_body = live_resp.json()
        assert live_body["export_file"]["filename"] == "sastra_report.docx"
        assert live_body["export_file"]["rel_path"] == "recordings/run_56_export.docx"

        dl_resp = client.get("/api/runs/56/export", headers=AUTH_HEADERS)
        assert dl_resp.status_code == 200
        assert dl_resp.content == b"DOCXCONTENT"
        assert "application/vnd.openxmlformats-officedocument.wordprocessingml.document" in dl_resp.headers["content-type"]
        assert 'attachment; filename="sastra_report.docx"' in dl_resp.headers.get("content-disposition", "")

        missing_resp = client.get("/api/runs/999/export", headers=AUTH_HEADERS)
        assert missing_resp.status_code == 404

    def test_timeline_modal_contains_export_download_button(self) -> None:
        static_dir = dashboard_server.STATIC_DIR
        index_html = (static_dir / "index.html").read_text(encoding="utf-8")
        app_js = (static_dir / "app.js").read_text(encoding="utf-8")
        assert "timelineDownloadExportBtn" in index_html
        assert "/api/runs/" in app_js and "/export" in app_js
        assert "Blob" in app_js or "createObjectURL" in app_js


class TestCloudRunStatelessRunIdsAndHydration:
    """TDVC suite for collision-free run IDs, live GCS isolation, and /api/runs hydration."""

    def test_unique_run_id_avoids_gcs_collision_and_live_hides_stale_gcs_while_running(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Any,
    ) -> None:
        import sys
        from pathlib import Path
        from webai_dashboard.process_manager import PlaybackProcessManager, PlaybackRun

        class FakeGCS:
            backend = "gcs"

            def list_files(self, prefix: str = "") -> List[str]:
                return [
                    "recordings/run_1_output.json",
                    "recordings/run_1.webm",
                    "recordings/run_10000001_output.json",
                ]

            def load_bytes(self, rel_path: str) -> bytes:
                if rel_path == "recordings/run_200_output.json":
                    return json.dumps({
                        "run_id": 200,
                        "result": {"success": True, "summary": "STALE GCS RESULT"},
                        "extracted_data": [{"stale": True}],
                    }).encode("utf-8")
                if rel_path == "recordings/run_200.webm":
                    return b"STALE_WEBM"
                raise FileNotFoundError(rel_path)

        mgr = PlaybackProcessManager()
        # Timestamp floor guarantees initial _next_run_id is never 1
        assert mgr._next_run_id > 1
        seeded = mgr.sync_next_run_id(client_dir=tmp_path, storage_adapter=FakeGCS())
        assert seeded >= 10000002

        script = tmp_path / "noop_sleep.py"
        script.write_text("import time\ntime.sleep(1)\n", encoding="utf-8")
        spawned_run = mgr.spawn(
            automation_id=0,
            execution_id=None,
            python_exe=Path(sys.executable),
            script=str(script),
            cwd=tmp_path,
            env=os.environ.copy(),
            api_url="http://localhost:8000",
            api_key="k",
        )
        try:
            assert spawned_run.run_id >= 10000002
            assert spawned_run.run_id != 1
        finally:
            mgr.stop_run(spawned_run.run_id)

        # While run #200 is RUNNING with no local files yet, GET /api/runs/200/live must NOT return stale GCS artifacts
        class RunningProc:
            pid = 1234

            def poll(self) -> Optional[int]:
                return None

        active_run = PlaybackRun(run_id=200, automation_id=0, execution_id=None, process=RunningProc())  # type: ignore[arg-type]
        monkeypatch.setattr(dashboard_server, "CLIENT_DIR", tmp_path)
        monkeypatch.setattr(dashboard_server, "_get_dashboard_storage", lambda: FakeGCS())
        monkeypatch.setattr(dashboard_server.process_manager, "get_run", lambda rid: active_run if rid == 200 else None)

        live_resp = client.get("/api/runs/200/live", headers=AUTH_HEADERS)
        assert live_resp.status_code == 200
        body = live_resp.json()
        assert body["status"] == "running"
        assert body["has_media"] is False
        assert body["media_type"] is None
        assert body["output_data"] is None

    def test_list_runs_hydrates_from_gcs_after_restart_sorted_desc(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Any,
    ) -> None:
        from webai_dashboard.process_manager import PlaybackProcessManager

        fresh_mgr = PlaybackProcessManager()
        assert fresh_mgr.list_runs() == []

        gcs_store = {
            "recordings/run_301_output.json": json.dumps({
                "run_id": 301,
                "saved_at": "2026-12-06T10:00:00+00:00",
                "result": {"success": False, "error": "Element timeout"},
                "extracted_data": None,
            }).encode("utf-8"),
            "recordings/run_405_output.json": json.dumps({
                "run_id": 405,
                "saved_at": "2026-12-06T11:00:00+00:00",
                "result": {"success": True, "summary": "Top 5 AI Startups exported"},
                "extracted_data": [{"name": "Acme"}],
            }).encode("utf-8"),
        }

        class FakeHydrateGCS:
            backend = "gcs"

            def list_files(self, prefix: str = "") -> List[str]:
                return [k for k in gcs_store if k.startswith(prefix)]

            def load_bytes(self, rel_path: str) -> bytes:
                if rel_path not in gcs_store:
                    raise FileNotFoundError(rel_path)
                return gcs_store[rel_path]

        monkeypatch.setattr(dashboard_server, "CLIENT_DIR", tmp_path)
        monkeypatch.setattr(dashboard_server, "process_manager", fresh_mgr)
        monkeypatch.setattr(dashboard_server, "_get_dashboard_storage", lambda: FakeHydrateGCS())

        resp = client.get("/api/runs", headers=AUTH_HEADERS)
        assert resp.status_code == 200
        runs = resp.json()
        assert [r["run_id"] for r in runs] == [405, 301]
        assert runs[0]["status"] == "success"
        assert "Top 5 AI Startups exported" in runs[0]["task_summary"]
        assert runs[1]["status"] == "failed"
        assert "Element timeout" in runs[1]["task_summary"]


class TestRunLogsPersistenceAndSiblingExports:
    """TDVC suite for persisted run logs, sibling cwd exports, start_url trim, and output card UI."""

    def test_collect_and_persist_exports_finds_sibling_local_server_excel(self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
        import time
        from webai_playwright.job_recorder import collect_and_persist_exports

        client_dir = tmp_path / "webai_playwright_python"
        sibling_server = tmp_path / "webai_local_server"
        client_dir.mkdir(parents=True)
        sibling_server.mkdir(parents=True)

        run_start_ts = time.time()
        xlsx_file = sibling_server / "sastra_courses.xlsx"
        xlsx_file.write_bytes(b"PK\x03\x04SIBLING_XLSX")

        # Put cwd elsewhere so discovery proves sibling scanning works independently of cwd
        elsewhere = tmp_path / "elsewhere"
        elsewhere.mkdir()
        monkeypatch.chdir(elsewhere)

        meta = collect_and_persist_exports(
            client_dir=client_dir,
            run_id=9607362,
            run_start_ts=run_start_ts,
            storage_adapter=None,
        )
        assert meta is not None
        assert meta["filename"] == "sastra_courses.xlsx"
        assert meta["rel_path"] == "recordings/run_9607362_export.xlsx"
        assert (client_dir / "recordings" / "run_9607362_export.xlsx").read_bytes() == b"PK\x03\x04SIBLING_XLSX"

        # Also verify dashboard autonomous endpoint strips trailing commas/whitespace from start_url
        def fake_post(url: str, **kwargs: Any) -> FakeResponse:
            return FakeResponse(404, {})

        monkeypatch.setattr(requests, "post", fake_post)
        monkeypatch.setattr(dashboard_server, "CLIENT_DIR", client_dir)
        monkeypatch.setattr(
            dashboard_server.process_manager,
            "spawn",
            lambda **kw: type("R", (), {"run_id": 777, "process": type("P", (), {"pid": 123})()})(),
        )
        resp = client.post(
            "/api/automations/autonomous",
            json={"task": "Extract courses", "start_url": "https://sastra.edu/courses, ; "},
            headers={**AUTH_HEADERS, "X-User-Role": "DEVELOPER"},
        )
        assert resp.status_code == 200
        generated = (client_dir / "generated_task.txt").read_text(encoding="utf-8")
        assert generated.splitlines()[0] == "Open https://sastra.edu/courses"

    def test_persisted_logs_and_elapsed_survive_process_manager_reset(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Any,
    ) -> None:
        import sys
        import time
        from pathlib import Path
        from webai_dashboard.process_manager import PlaybackProcessManager

        gcs_saved: Dict[str, Any] = {}

        class FakeGCS:
            backend = "gcs"

            def save_json(self, rel: str, data: Any) -> str:
                gcs_saved[rel] = data
                return f"gs://bucket/{rel}"

            def load_bytes(self, rel: str) -> bytes:
                if rel not in gcs_saved:
                    raise FileNotFoundError(rel)
                return json.dumps(gcs_saved[rel]).encode("utf-8")

            def list_files(self, prefix: str = "") -> List[str]:
                return [k for k in gcs_saved if k.startswith(prefix)]

        client_dir = tmp_path / "client"
        client_dir.mkdir(parents=True)

        script = tmp_path / "quick_log.py"
        script.write_text("print('Line one action', flush=True)\n", encoding="utf-8")

        mgr = PlaybackProcessManager()
        mgr.set_artifacts_context(client_dir=client_dir, storage_getter=lambda: FakeGCS())
        run = mgr.spawn(
            automation_id=0,
            execution_id=None,
            python_exe=Path(sys.executable),
            script=str(script),
            cwd=tmp_path,
            env=os.environ.copy(),
            api_url="http://localhost:8000",
            api_key="test-key",
        )
        deadline = time.time() + 4.0
        while time.time() < deadline and f"recordings/run_{run.run_id}_logs.json" not in gcs_saved:
            time.sleep(0.05)

        logs_rel = f"recordings/run_{run.run_id}_logs.json"
        assert logs_rel in gcs_saved
        assert gcs_saved[logs_rel]["elapsed_sec"] >= 0.0
        assert any("Line one action" in entry["text"] for entry in gcs_saved[logs_rel]["logs"])

        # Remove local file and reset PlaybackProcessManager to simulate Cloud Run restart (only GCS remains)
        local_logs_file = client_dir / "recordings" / f"run_{run.run_id}_logs.json"
        if local_logs_file.exists():
            local_logs_file.unlink()
        gcs_saved[f"recordings/run_{run.run_id}_output.json"] = {
            "run_id": run.run_id,
            "saved_at": "2026-12-06T12:00:00+00:00",
            "result": {"success": True, "summary": "Completed extraction"},
            "extracted_data": [{"course": "CS101"}],
            "logs": gcs_saved[logs_rel]["logs"],
            "elapsed_sec": gcs_saved[logs_rel]["elapsed_sec"],
        }

        fresh_mgr = PlaybackProcessManager()
        monkeypatch.setattr(dashboard_server, "CLIENT_DIR", client_dir)
        monkeypatch.setattr(dashboard_server, "process_manager", fresh_mgr)
        monkeypatch.setattr(dashboard_server, "_get_dashboard_storage", lambda: FakeGCS())

        live_resp = client.get(f"/api/runs/{run.run_id}/live", headers=AUTH_HEADERS)
        assert live_resp.status_code == 200
        live = live_resp.json()
        assert live["elapsed_sec"] == gcs_saved[logs_rel]["elapsed_sec"]
        assert any("Line one action" in item["text"] for item in live["logs"])

        runs_resp = client.get("/api/runs", headers=AUTH_HEADERS)
        assert runs_resp.status_code == 200
        hydrated = next(r for r in runs_resp.json() if r["run_id"] == run.run_id)
        assert hydrated["elapsed_sec"] == gcs_saved[logs_rel]["elapsed_sec"]

    def test_app_js_render_output_card_uses_summary_and_collapsible_raw_json(self) -> None:
        app_js = (dashboard_server.STATIC_DIR / "app.js").read_text(encoding="utf-8")
        assert "<details" in app_js
        assert "Raw Execution JSON" in app_js

    def test_collect_and_persist_exports_prefers_xlsx_over_newer_docx(self, tmp_path: Any) -> None:
        import time
        from webai_playwright.job_recorder import collect_and_persist_exports

        client_dir = tmp_path / "webai_playwright_python"
        client_dir.mkdir(parents=True)
        run_start_ts = time.time() - 1.0

        txt_file = client_dir / "extracted_output.txt"
        xlsx_file = client_dir / "extracted_output.xlsx"
        docx_file = client_dir / "extracted_output.docx"
        txt_file.write_text("summary", encoding="utf-8")
        xlsx_file.write_bytes(b"PK\x03\x04EXCEL_PRIORITY")
        docx_file.write_bytes(b"PK\x03\x04DOCX_NEWER")

        base_t = time.time()
        os.utime(txt_file, (base_t, base_t))
        os.utime(xlsx_file, (base_t + 0.1, base_t + 0.1))
        os.utime(docx_file, (base_t + 0.2, base_t + 0.2))

        meta = collect_and_persist_exports(
            client_dir=client_dir,
            run_id=9763245,
            run_start_ts=run_start_ts,
            storage_adapter=None,
        )
        assert meta is not None
        assert meta["filename"] == "extracted_output.xlsx"
        assert meta["rel_path"] == "recordings/run_9763245_export.xlsx"
        assert (client_dir / "recordings" / "run_9763245_export.xlsx").read_bytes() == b"PK\x03\x04EXCEL_PRIORITY"


# ---------------------------------------------------------------------------
# Integration tests — require a live API server (auto-skip otherwise)
# ---------------------------------------------------------------------------

def _api_server_online() -> bool:
    """Return True when a real API server answers on WEBAI_API_URL."""
    try:
        return requests.get(f"{dashboard_server.API_URL}/health", timeout=2).status_code == 200
    except requests.RequestException:
        return False


pytestmark_integration = pytest.mark.skipif(
    not _api_server_online(),
    reason="API server offline — start it (port 8000) to run integration tests",
)


@pytestmark_integration
class TestLiveApiServer:
    """End-to-end proxy chain against a real API server (no browser launched)."""

    def test_live_health_reports_api_online(self) -> None:
        resp = client.get("/api/health")
        assert resp.status_code == 200
        assert resp.json()["api_server"] == "online"

    def test_live_list_automations(self) -> None:
        resp = client.get("/api/automations", headers=AUTH_HEADERS)
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)

    def test_live_list_executions(self) -> None:
        resp = client.get("/api/executions", headers=AUTH_HEADERS)
        assert resp.status_code == 200
        executions = resp.json()
        assert isinstance(executions, list)
        if executions:
            assert "live_status" in executions[0]

    def test_live_run_unknown_automation_is_404(self) -> None:
        resp = client.post("/api/automations/run", json={"automation_id": 999999}, headers=AUTH_HEADERS)
        assert resp.status_code == 404
