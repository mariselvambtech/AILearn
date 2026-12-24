"""
Standalone Remote Worker Agent for WebAI Automation (UiPath-style Unattended/Attended Runner).

Connects outbound via WSS to the Cloud Run Control Plane (/ws/worker), reports
10s CPU/RAM heartbeats, executes dispatched autonomous or guided Playwright jobs
using Cloud Run's AI Brain tunnel (/ws/ai-bridge), streams live logs and on-demand
CDP JPEG frames, and uploads recordings/exports back to /api/runs/{run_id}/artifacts.
"""
from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass, field
import json
import os
import platform
import re
import socket
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse, urlunparse

import psutil
import requests
import websockets
from dotenv import load_dotenv

WORKER_DIR = Path(__file__).resolve().parent
REPO_ROOT = Path(os.getenv("WEBAI_REPO_DIR") or WORKER_DIR.parent).resolve()
CLIENT_DIR = REPO_ROOT / "webai_playwright_python"

EXPORT_EXTENSIONS = {".xlsx", ".csv", ".docx", ".txt"}
EXCLUDED_EXPORT_NAMES = {
    "generated_task.txt",
    "recorded_steps.json",
    "requirements.txt",
    "plan_cache.json",
}


def normalize_control_plane_urls(raw_url: str) -> Tuple[str, str]:
    """
    Convert CONTROL_PLANE_URL into `(ws_base_url, http_base_url)` without trailing slashes.
    """
    cleaned = (raw_url or "ws://127.0.0.1:8080").strip().rstrip("/")
    parsed = urlparse(cleaned)
    scheme = (parsed.scheme or "ws").lower()
    if scheme in ("https", "wss"):
        ws_scheme, http_scheme = "wss", "https"
    else:
        ws_scheme, http_scheme = "ws", "http"
    netloc = parsed.netloc or parsed.path
    base_path = parsed.path if parsed.netloc else ""
    base_path = base_path.rstrip("/")
    ws_base = urlunparse((ws_scheme, netloc, base_path, "", "", ""))
    http_base = urlunparse((http_scheme, netloc, base_path, "", "", ""))
    return ws_base, http_base


def resolve_worker_python() -> Path:
    """Prefer the Playwright client virtualenv Python interpreter when present."""
    override = (os.getenv("WEBAI_PYTHON_EXE") or "").strip()
    if override and Path(override).exists():
        return Path(override)
    for candidate in (
        CLIENT_DIR / ".venv" / "Scripts" / "python.exe",
        CLIENT_DIR / ".venv" / "bin" / "python",
        REPO_ROOT / "webai_local_server" / ".venv" / "Scripts" / "python.exe",
    ):
        if candidate.exists():
            return candidate
    return Path(sys.executable)


def find_latest_export_file(client_dir: Path, run_id: int, run_start_ts: float) -> Optional[Path]:
    """
    Scan recordings/, webai_playwright_python/, and repo root for a freshly
    created export artifact (.xlsx, .csv, .docx, .txt).
    """
    rec_dir = client_dir / "recordings"
    for ext in (".xlsx", ".csv", ".docx", ".txt"):
        direct = rec_dir / f"run_{run_id}_export{ext}"
        if direct.exists() and direct.is_file():
            return direct

    cutoff = float(run_start_ts) - 2.0
    candidates: List[Tuple[float, Path]] = []
    for search_dir in (rec_dir, client_dir, client_dir.parent):
        if not search_dir.exists():
            continue
        for item in search_dir.iterdir():
            if not item.is_file():
                continue
            low = item.name.lower()
            if low in EXCLUDED_EXPORT_NAMES:
                continue
            if low.startswith("run_") and any(
                tag in low for tag in ("_output", "_logs", "_live", "_export")
            ):
                continue
            if item.suffix.lower() not in EXPORT_EXTENSIONS:
                continue
            try:
                mtime = item.stat().st_mtime
                if mtime >= cutoff:
                    candidates.append((mtime, item))
            except OSError:
                continue
    if not candidates:
        return None
    candidates.sort(key=lambda pair: pair[0], reverse=True)
    return candidates[0][1]


def upload_run_artifacts(
    *,
    http_base: str,
    worker_key: str,
    client_dir: Path,
    run_id: int,
    run_start_ts: float,
    captured_logs: List[Dict[str, Any]],
    final_status: str,
    elapsed_sec: float,
) -> None:
    """
    Package run recording, failure screenshot, output/logs JSON, and export file
    and POST to Control Plane, logging a warning if the expected ``.webm`` is missing.
    """
    rec_dir = client_dir / "recordings"
    rec_dir.mkdir(parents=True, exist_ok=True)

    webm_path = rec_dir / f"run_{run_id}.webm"
    if not webm_path.exists() or not webm_path.is_file():
        print(f"[worker] WARN: recording video missing for run {run_id}: {webm_path} not found.", flush=True)

    logs_path = rec_dir / f"run_{run_id}_logs.json"
    if not logs_path.exists():
        logs_payload = {
            "run_id": run_id,
            "status": final_status,
            "elapsed_sec": round(elapsed_sec, 2),
            "logs": captured_logs[-400:],
        }
        logs_path.write_text(json.dumps(logs_payload, indent=2, ensure_ascii=False), encoding="utf-8")

    files_to_close = []
    multipart_files: Dict[str, Tuple[str, Any, str]] = {}

    def _attach(field_name: str, path: Optional[Path], content_type: str) -> None:
        if path is not None and path.exists() and path.is_file():
            fh = path.open("rb")
            files_to_close.append(fh)
            multipart_files[field_name] = (path.name, fh, content_type)

    _attach("recording_webm", webm_path, "video/webm")
    _attach("failure_png", rec_dir / f"run_{run_id}.png", "image/png")
    _attach("output_json", rec_dir / f"run_{run_id}_output.json", "application/json")
    _attach("logs_json", logs_path, "application/json")

    export_path = find_latest_export_file(client_dir, run_id, run_start_ts)
    if export_path is not None:
        _attach("export_file", export_path, "application/octet-stream")

    if not multipart_files:
        return

    try:
        resp = requests.post(
            f"{http_base}/api/runs/{run_id}/artifacts",
            headers={"X-Worker-Key": worker_key},
            files=multipart_files,
            timeout=90,
        )
        if resp.status_code != 200:
            print(f"[worker] WARN: artifact upload returned {resp.status_code}: {resp.text}")
        else:
            print(f"[worker] Uploaded {len(multipart_files)} artifact(s) for run {run_id}.")
    except Exception as exc:
        print(f"[worker] WARN: artifact upload failed for run {run_id}: {exc}")
    finally:
        for fh in files_to_close:
            try:
                fh.close()
            except Exception:
                pass


@dataclass
class ActiveJobState:
    """Tracks the currently running local Playwright job on this worker."""

    run_id: int
    process: Optional[subprocess.Popen] = None
    stream_enabled: bool = False
    stop_requested: bool = False
    started_at: float = field(default_factory=time.monotonic)
    logs: List[Dict[str, Any]] = field(default_factory=list)


class RemoteWorkerAgent:
    """Persistent WebSocket worker agent for executing Control Plane jobs locally."""

    def __init__(self) -> None:
        load_dotenv(WORKER_DIR / ".env", override=False)
        load_dotenv(REPO_ROOT / ".env", override=False)

        self.ws_base, self.http_base = normalize_control_plane_urls(
            os.getenv("CONTROL_PLANE_URL", "ws://127.0.0.1:8080")
        )
        self.worker_key = (
            os.getenv("WORKER_API_KEY") or os.getenv("WEBAI_DEFAULT_API_KEY") or ""
        ).strip()
        if not self.worker_key:
            raise RuntimeError("WORKER_API_KEY (or WEBAI_DEFAULT_API_KEY) must be set in worker/.env")

        self.machine_name = (os.getenv("MACHINE_NAME") or socket.gethostname()).strip()
        raw_id = (os.getenv("MACHINE_ID") or self.machine_name).strip().lower()
        self.machine_id = re.sub(r"[^a-z0-9_-]+", "-", raw_id).strip("-") or "worker-node"
        self.os_info = f"{platform.system()} {platform.release()}".strip()
        self.max_steps = max(1, int(os.getenv("MAX_STEPS", "25") or "25"))
        default_headless = "false" if platform.system().lower().startswith("win") else "false"
        self.headless = (os.getenv("WEBAI_HEADLESS") or default_headless).strip().lower()
        self.recording_mode = (os.getenv("WEBAI_RECORDING_MODE") or "").strip().lower() or "all_jobs"
        raw_retention = (os.getenv("WEBAI_RETENTION_DAYS") or "").strip()
        try:
            self.retention_days = max(1, int(raw_retention)) if raw_retention else 7
        except ValueError:
            self.retention_days = 7
        self.active_job: Optional[ActiveJobState] = None
        self._ws_send_lock = asyncio.Lock()

    async def _send_json(self, ws: Any, payload: Dict[str, Any]) -> None:
        async with self._ws_send_lock:
            await ws.send(json.dumps(payload))

    async def _heartbeat_loop(self, ws: Any) -> None:
        psutil.cpu_percent(interval=None)
        while True:
            await asyncio.sleep(10)
            cpu = psutil.cpu_percent(interval=None)
            ram = psutil.virtual_memory().percent
            await self._send_json(
                ws,
                {
                    "type": "heartbeat",
                    "machine_id": self.machine_id,
                    "cpu_percent": cpu,
                    "ram_percent": ram,
                    "os_info": self.os_info,
                },
            )

    async def _execute_job(self, ws: Any, job_msg: Dict[str, Any]) -> None:
        """Spawn the local runner subprocess non-interactively with recording config, stream logs/frames, and upload artifacts."""
        run_id = int(job_msg["run_id"])
        mode = str(job_msg.get("mode") or "autonomous").strip().lower()
        task_text = str(job_msg.get("task_text") or "").strip()
        steps = job_msg.get("steps") or []
        save_as_skill = job_msg.get("save_as_skill")
        max_steps = int(job_msg.get("max_steps") or self.max_steps)
        execution_id = job_msg.get("execution_id")

        CLIENT_DIR.mkdir(parents=True, exist_ok=True)
        (CLIENT_DIR / "recordings").mkdir(parents=True, exist_ok=True)
        (CLIENT_DIR / "generated_task.txt").write_text(task_text + "\n", encoding="utf-8")
        if mode == "guided" and steps:
            (CLIENT_DIR / "recorded_steps.json").write_text(json.dumps(steps, indent=2), encoding="utf-8")

        script_name = "run_from_task_txt_guided.py" if mode == "guided" else "run_autonomous.py"
        python_exe = resolve_worker_python()

        child_env = os.environ.copy()
        ai_bridge_url = f"{self.ws_base}/ws/ai-bridge"
        child_env["WEBAI_WS_URL"] = ai_bridge_url
        child_env["WEBSOCKET_URL"] = ai_bridge_url
        child_env["TOKEN"] = os.getenv("TOKEN") or os.getenv("AI_TOKEN") or "cloud-session-token"
        child_env["WEBAI_RUN_ID"] = str(run_id)
        child_env["WEBAI_MAX_ROUNDS"] = str(max_steps)
        child_env["MAX_STEPS"] = str(max_steps)
        child_env["WEBAI_HEADLESS"] = self.headless
        child_env["STORAGE_BACKEND"] = "local"
        child_env["WEBAI_NON_INTERACTIVE"] = "1"
        rec_mode = str(job_msg.get("recording_mode") or "").strip().lower() or self.recording_mode
        raw_ret = job_msg.get("retention_days")
        try:
            ret_days = max(1, int(raw_ret)) if raw_ret is not None and str(raw_ret).strip() != "" else self.retention_days
        except (TypeError, ValueError):
            ret_days = self.retention_days
        child_env["WEBAI_RECORDING_MODE"] = rec_mode
        child_env["WEBAI_RETENTION_DAYS"] = str(ret_days)
        child_env["PYTHONUNBUFFERED"] = "1"
        child_env["PYTHONIOENCODING"] = "utf-8:replace"
       
        if execution_id is not None:
            child_env["WEBAI_EXECUTION_ID"] = str(execution_id)
        if save_as_skill:
            child_env["WEBAI_SAVE_SKILL_NAME"] = str(save_as_skill)

        run_start_ts = time.time()
        job = ActiveJobState(run_id=run_id)
        self.active_job = job

        proc = subprocess.Popen(
            [str(python_exe), script_name],
            cwd=str(CLIENT_DIR),
            env=child_env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        job.process = proc

        async def _stream_stdout() -> None:
            loop = asyncio.get_running_loop()
            assert proc.stdout is not None
            while True:
                line = await loop.run_in_executor(None, proc.stdout.readline)
                if not line:
                    break
                cleaned = line.rstrip("\r\n")
                if not cleaned:
                    continue
                offset = round(max(0.0, time.monotonic() - job.started_at), 2)
                low = cleaned.lower()
                level = "ERROR" if any(t in low for t in ("traceback", "[error]", "error:", "failed")) else ("WARN" if "warn" in low else "INFO")
                job.logs.append({"offset_sec": offset, "level": level, "text": cleaned})
                print(f"[run-{run_id}] {cleaned}", flush=True)
                try:
                    await self._send_json(
                        ws,
                        {"type": "run_log", "run_id": run_id, "level": level, "text": cleaned},
                    )
                except Exception:
                    pass

        async def _stream_frames() -> None:
            live_jpg = CLIENT_DIR / "recordings" / f"run_{run_id}_live.jpg"
            last_bytes: Optional[bytes] = None
            while proc.poll() is None:
                if job.stream_enabled and live_jpg.exists():
                    try:
                        raw = live_jpg.read_bytes()
                        if raw and raw != last_bytes:
                            last_bytes = raw
                            await self._send_json(
                                ws,
                                {
                                    "type": "live_frame",
                                    "run_id": run_id,
                                    "jpeg_b64": base64.b64encode(raw).decode("ascii"),
                                },
                            )
                    except Exception:
                        pass
                await asyncio.sleep(0.2)

        rc = 1
        final_status = "failed"
        try:
            await asyncio.gather(_stream_stdout(), _stream_frames())
            rc = proc.wait()
            if job.stop_requested:
                final_status = "stopped"
            else:
                final_status = "success" if rc == 0 else "failed"
        except Exception as exc:
            job.logs.append({"offset_sec": 0.0, "level": "ERROR", "text": f"Worker execution error: {exc}"})
            final_status = "failed"
        finally:
            elapsed = time.monotonic() - job.started_at
            await asyncio.to_thread(
                upload_run_artifacts,
                http_base=self.http_base,
                worker_key=self.worker_key,
                client_dir=CLIENT_DIR,
                run_id=run_id,
                run_start_ts=run_start_ts,
                captured_logs=job.logs,
                final_status=final_status,
                elapsed_sec=elapsed,
            )
            try:
                await self._send_json(
                    ws,
                    {
                        "type": "run_finished",
                        "run_id": run_id,
                        "machine_id": self.machine_id,
                        "status": final_status,
                        "returncode": rc,
                    },
                )
            except Exception:
                pass
            self.active_job = None

    def _stop_active_job(self, run_id: int) -> None:
        job = self.active_job
        if job is None or job.run_id != run_id or job.process is None:
            return
        job.stop_requested = True
        if job.process.poll() is None:
            try:
                job.process.terminate()
            except Exception:
                pass

    async def run_forever(self) -> None:
        """Maintain persistent outbound WebSocket connection with exponential backoff (2s -> 30s)."""
        backoff = 2.0
        worker_ws_url = f"{self.ws_base}/ws/worker"

        while True:
            hb_task: Optional[asyncio.Task] = None
            active_run_task: Optional[asyncio.Task] = None
            try:
                print(f"[worker] Connecting to Control Plane: {worker_ws_url} as '{self.machine_id}'...")
                connect_kwargs: Dict[str, Any] = {
                    "max_size": None,
                    "ping_interval": 20,
                    "ping_timeout": 60,
                }
                headers = {"X-Worker-Key": self.worker_key}
                try:
                    ws_ctx = websockets.connect(worker_ws_url, additional_headers=headers, **connect_kwargs)
                except TypeError:
                    ws_ctx = websockets.connect(worker_ws_url, extra_headers=headers, **connect_kwargs)

                async with ws_ctx as ws:
                    backoff = 2.0
                    psutil.cpu_percent(interval=None)
                    await self._send_json(
                        ws,
                        {
                            "type": "register",
                            "machine_id": self.machine_id,
                            "machine_name": self.machine_name,
                            "os_info": self.os_info,
                            "cpu_percent": psutil.cpu_percent(interval=None),
                            "ram_percent": psutil.virtual_memory().percent,
                        },
                    )
                    hb_task = asyncio.create_task(self._heartbeat_loop(ws))

                    async for raw in ws:
                        try:
                            msg = json.loads(raw)
                        except json.JSONDecodeError:
                            continue
                        mtype = msg.get("type")
                        if mtype == "registered":
                            print(f"[worker] Registered with Control Plane ({self.machine_id} / {self.os_info}).")
                        elif mtype == "start_run":
                            if active_run_task is None or active_run_task.done():
                                active_run_task = asyncio.create_task(self._execute_job(ws, msg))
                        elif mtype == "stop_run":
                            rid = msg.get("run_id")
                            if rid is not None:
                                self._stop_active_job(int(rid))
                        elif mtype == "stream_control":
                            rid = msg.get("run_id")
                            if self.active_job is not None and (rid is None or int(rid) == self.active_job.run_id):
                                self.active_job.stream_enabled = bool(msg.get("enabled"))
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                print(f"[worker] Connection lost: {exc}. Reconnecting in {backoff:.0f}s...")
            finally:
                if hb_task is not None:
                    hb_task.cancel()

            await asyncio.sleep(backoff)
            backoff = min(30.0, backoff * 2.0)


def main() -> None:
    """Entrypoint for the standalone remote worker agent."""
    agent = RemoteWorkerAgent()
    try:
        asyncio.run(agent.run_forever())
    except KeyboardInterrupt:
        print("\n[worker] Shutting down cleanly.")


if __name__ == "__main__":
    main()
