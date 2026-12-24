"""
Modular Worker Hub for Distributed Remote Worker Orchestration (Rule 9 Isolation).

Manages persistent WebSocket connections from remote Windows/Linux worker agents,
atomic machine state transitions (online -> busy -> online), bounded single-slot
latest-frame MJPEG buffers, on-demand stream_control viewer tracking, and
optional debounced Supabase telemetry persistence.
"""
from __future__ import annotations

import asyncio
import hmac
import os
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import requests


def resolve_expected_worker_key() -> str:
    """Resolve the shared secret used to authenticate remote workers."""
    key = (os.getenv("WORKER_API_KEY") or "").strip()
    if key:
        return key
    return (os.getenv("WEBAI_DEFAULT_API_KEY") or "").strip()


@dataclass
class WorkerConnection:
    """Live registration and telemetry snapshot for a connected remote worker."""

    machine_id: str
    machine_name: str
    os_info: str = "Unknown OS"
    cpu_percent: float = 0.0
    ram_percent: float = 0.0
    status: str = "online"  # "online" | "busy" | "offline"
    active_run_id: Optional[int] = None
    last_heartbeat: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    websocket: Optional[Any] = None
    loop: Optional[asyncio.AbstractEventLoop] = None
    _send_lock: Optional[asyncio.Lock] = field(default=None, init=False, repr=False)

    async def send_json(self, payload: Dict[str, Any]) -> bool:
        """Send a JSON message to this worker over its WebSocket connection."""
        ws = self.websocket
        if ws is None:
            return False
        if self._send_lock is None:
            self._send_lock = asyncio.Lock()
        try:
            current_loop = asyncio.get_running_loop()
        except RuntimeError:
            current_loop = None

        if self.loop is not None and current_loop is not self.loop and not self.loop.is_closed():
            fut = asyncio.run_coroutine_threadsafe(self._locked_send(ws, payload), self.loop)
            try:
                fut.result(timeout=5.0)
                return True
            except Exception:
                return False

        try:
            await self._locked_send(ws, payload)
            return True
        except Exception:
            return False

    async def _locked_send(self, ws: Any, payload: Dict[str, Any]) -> None:
        if self._send_lock is None:
            self._send_lock = asyncio.Lock()
        async with self._send_lock:
            await ws.send_json(payload)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize machine state for GET /api/machines."""
        return {
            "machine_id": self.machine_id,
            "machine_name": self.machine_name,
            "os_info": self.os_info,
            "cpu_percent": round(float(self.cpu_percent), 1),
            "ram_percent": round(float(self.ram_percent), 1),
            "status": self.status,
            "active_run_id": self.active_run_id,
            "last_heartbeat": self.last_heartbeat.isoformat(),
        }


class WorkerRegistry:
    """
    Thread-safe registry for remote WebAI worker agents.

    Coordinates atomic job reservation, bounded 1-frame-per-run buffers,
    on-demand MJPEG viewer toggling, and debounced Supabase syncing.
    """

    def __init__(
        self,
        supabase_url: Optional[str] = None,
        supabase_key: Optional[str] = None,
        http_client: Optional[Any] = None,
        supabase_debounce_sec: float = 20.0,
    ) -> None:
        self._lock = threading.RLock()
        self._workers: Dict[str, WorkerConnection] = {}
        self._run_to_machine: Dict[int, str] = {}
        # Bounded single-slot latest-frame buffer: strictly one bytes object per active run_id
        self._latest_frames: Dict[int, bytes] = {}
        self._viewer_counts: Dict[int, int] = {}
        self._supabase_url = (supabase_url if supabase_url is not None else os.getenv("SUPABASE_URL", "")).strip().rstrip("/")
        self._supabase_key = (
            supabase_key
            if supabase_key is not None
            else (os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_ANON_KEY") or "")
        ).strip()
        self._http_client = http_client
        self._supabase_debounce_sec = max(1.0, float(supabase_debounce_sec))
        self._last_supabase_sync: Dict[str, float] = {}

    def authenticate(self, candidate_key: Optional[str]) -> bool:
        """Verify worker credentials against WORKER_API_KEY (or WEBAI_DEFAULT_API_KEY fallback)."""
        expected = resolve_expected_worker_key()
        supplied = (candidate_key or "").strip()
        if not expected or not supplied:
            return False
        return hmac.compare_digest(supplied, expected)

    def register_worker(
        self,
        *,
        machine_id: str,
        machine_name: str,
        os_info: str = "Unknown OS",
        cpu_percent: float = 0.0,
        ram_percent: float = 0.0,
        websocket: Optional[Any] = None,
        loop: Optional[asyncio.AbstractEventLoop] = None,
    ) -> WorkerConnection:
        """Register or reconnect a worker and mark it online."""
        clean_id = (machine_id or "").strip()
        if not clean_id:
            raise ValueError("machine_id is required")
        clean_name = (machine_name or clean_id).strip()
        with self._lock:
            worker = WorkerConnection(
                machine_id=clean_id,
                machine_name=clean_name,
                os_info=(os_info or "Unknown OS").strip(),
                cpu_percent=float(cpu_percent or 0.0),
                ram_percent=float(ram_percent or 0.0),
                status="online",
                active_run_id=None,
                last_heartbeat=datetime.now(timezone.utc),
                websocket=websocket,
                loop=loop,
            )
            self._workers[clean_id] = worker
        self._maybe_sync_supabase(worker, force=True)
        return worker

    def update_heartbeat(
        self,
        machine_id: str,
        *,
        cpu_percent: Optional[float] = None,
        ram_percent: Optional[float] = None,
        os_info: Optional[str] = None,
    ) -> Optional[WorkerConnection]:
        """Update worker telemetry and refresh last_heartbeat timestamp."""
        with self._lock:
            worker = self._workers.get(machine_id)
            if worker is None:
                return None
            if cpu_percent is not None:
                worker.cpu_percent = float(cpu_percent)
            if ram_percent is not None:
                worker.ram_percent = float(ram_percent)
            if os_info:
                worker.os_info = str(os_info)
            worker.last_heartbeat = datetime.now(timezone.utc)
            if worker.status == "offline":
                worker.status = "busy" if worker.active_run_id is not None else "online"
        self._maybe_sync_supabase(worker, force=False)
        return worker

    def mark_offline(self, machine_id: str, websocket: Optional[Any] = None) -> Optional[int]:
        """
        Mark a worker offline on WebSocket disconnect.

        Returns the active_run_id if the worker disconnected mid-run so the
        Control Plane can finalize the orphaned remote run cleanly.
        """
        orphaned_run_id: Optional[int] = None
        worker: Optional[WorkerConnection] = None
        with self._lock:
            worker = self._workers.get(machine_id)
            if worker is None:
                return None
            # Guard against an older socket's finally-block clobbering a newer reconnect
            if websocket is not None and worker.websocket is not None and worker.websocket is not websocket:
                return None
            orphaned_run_id = worker.active_run_id
            if orphaned_run_id is not None:
                self._run_to_machine.pop(orphaned_run_id, None)
                self._latest_frames.pop(orphaned_run_id, None)
            worker.status = "offline"
            worker.active_run_id = None
            worker.websocket = None
            worker.loop = None
            worker.last_heartbeat = datetime.now(timezone.utc)
        self._maybe_sync_supabase(worker, force=True)
        return orphaned_run_id

    def get_worker(self, machine_id: str) -> Optional[WorkerConnection]:
        """Return the WorkerConnection for a given machine_id, if registered."""
        with self._lock:
            return self._workers.get(machine_id)

    def get_worker_for_run(self, run_id: int) -> Optional[WorkerConnection]:
        """Look up the worker currently or previously assigned to run_id."""
        with self._lock:
            machine_id = self._run_to_machine.get(run_id)
            if not machine_id:
                return None
            return self._workers.get(machine_id)

    def reserve_worker_for_run(self, machine_id: str, run_id: int) -> bool:
        """
        Atomically transition a worker from 'online' -> 'busy' for run_id.

        Returns False if the worker is missing, offline, or already busy.
        """
        worker: Optional[WorkerConnection] = None
        with self._lock:
            worker = self._workers.get(machine_id)
            if worker is None or worker.status != "online" or worker.websocket is None:
                return False
            worker.status = "busy"
            worker.active_run_id = run_id
            self._run_to_machine[run_id] = machine_id
        self._maybe_sync_supabase(worker, force=True)
        return True

    def release_worker_from_run(self, machine_id: str, run_id: Optional[int] = None) -> None:
        """Atomically transition a worker from 'busy' -> 'online' after run completion."""
        worker: Optional[WorkerConnection] = None
        with self._lock:
            worker = self._workers.get(machine_id)
            if run_id is not None:
                self._run_to_machine.pop(run_id, None)
                self._latest_frames.pop(run_id, None)
            if worker is None:
                return
            if run_id is not None and worker.active_run_id not in (None, run_id):
                return
            worker.active_run_id = None
            worker.status = "online" if worker.websocket is not None else "offline"
        self._maybe_sync_supabase(worker, force=True)

    async def send_to_worker(self, machine_id: str, payload: Dict[str, Any]) -> bool:
        """Send a JSON command payload to the specified worker."""
        worker = self.get_worker(machine_id)
        if worker is None:
            return False
        return await worker.send_json(payload)

    def set_latest_frame(self, run_id: int, frame_bytes: bytes) -> None:
        """Overwrite the single-slot JPEG frame buffer for run_id."""
        if not frame_bytes:
            return
        with self._lock:
            self._latest_frames[run_id] = frame_bytes

    def get_latest_frame(self, run_id: int) -> Optional[bytes]:
        """Read the latest JPEG frame bytes for run_id without popping."""
        with self._lock:
            return self._latest_frames.get(run_id)

    def clear_run_frames(self, run_id: int) -> None:
        """Remove buffered frame data and viewer counts for a completed run."""
        with self._lock:
            self._latest_frames.pop(run_id, None)
            self._viewer_counts.pop(run_id, None)

    async def add_stream_viewer(self, run_id: int) -> int:
        """
        Increment active MJPEG viewer count for run_id.

        Sends {"type": "stream_control", "run_id": run_id, "enabled": True} to
        the owning worker only on the 0 -> 1 viewer transition.
        """
        should_enable = False
        worker: Optional[WorkerConnection] = None
        with self._lock:
            prev = self._viewer_counts.get(run_id, 0)
            count = prev + 1
            self._viewer_counts[run_id] = count
            if prev == 0:
                should_enable = True
                machine_id = self._run_to_machine.get(run_id)
                if machine_id:
                    worker = self._workers.get(machine_id)
        if should_enable and worker is not None:
            await worker.send_json({"type": "stream_control", "run_id": run_id, "enabled": True})
        return count

    async def remove_stream_viewer(self, run_id: int) -> int:
        """
        Decrement active MJPEG viewer count for run_id.

        Sends {"type": "stream_control", "run_id": run_id, "enabled": False} to
        the owning worker only on the 1 -> 0 viewer transition.
        """
        should_disable = False
        worker: Optional[WorkerConnection] = None
        with self._lock:
            prev = self._viewer_counts.get(run_id, 0)
            count = max(0, prev - 1)
            if count == 0:
                self._viewer_counts.pop(run_id, None)
            else:
                self._viewer_counts[run_id] = count
            if prev > 0 and count == 0:
                should_disable = True
                machine_id = self._run_to_machine.get(run_id)
                if machine_id:
                    worker = self._workers.get(machine_id)
        if should_disable and worker is not None:
            await worker.send_json({"type": "stream_control", "run_id": run_id, "enabled": False})
        return count

    def list_machines(self) -> List[Dict[str, Any]]:
        """Return built-in Cloud Run runner plus all registered remote workers."""
        machines: List[Dict[str, Any]] = [
            {
                "machine_id": "cloud_run",
                "machine_name": "Cloud Run (Built-in)",
                "os_info": "Linux Container",
                "cpu_percent": 0.0,
                "ram_percent": 0.0,
                "status": "online",
                "active_run_id": None,
                "last_heartbeat": datetime.now(timezone.utc).isoformat(),
            }
        ]
        with self._lock:
            ordered = sorted(
                self._workers.values(),
                key=lambda w: (w.status == "offline", w.machine_name.lower(), w.machine_id),
            )
            machines.extend(w.to_dict() for w in ordered)
        return machines

    def _get_shared_http_client(self) -> Any:
        if self._http_client is None:
            self._http_client = requests.Session()
        return self._http_client

    def _maybe_sync_supabase(self, worker: Optional[WorkerConnection], force: bool = False) -> None:
        """
        Best-effort debounced upsert into Supabase `worker_machines` table.

        Skips silently if SUPABASE_URL / SUPABASE_ANON_KEY are not configured,
        and limits writes to at most once every 20s per machine unless forced
        by a connect/disconnect/status transition.
        """
        if worker is None or not self._supabase_url or not self._supabase_key:
            return
        now = time.monotonic()
        with self._lock:
            last = self._last_supabase_sync.get(worker.machine_id, 0.0)
            if not force and (now - last) < self._supabase_debounce_sec:
                return
            self._last_supabase_sync[worker.machine_id] = now

        payload = {
            "machine_id": worker.machine_id,
            "machine_name": worker.machine_name,
            "os_info": worker.os_info,
            "cpu_percent": round(float(worker.cpu_percent), 1),
            "ram_percent": round(float(worker.ram_percent), 1),
            "status": worker.status,
            "active_run_id": worker.active_run_id,
            "last_heartbeat": worker.last_heartbeat.isoformat(),
        }
        headers = {
            "apikey": self._supabase_key,
            "Authorization": f"Bearer {self._supabase_key}",
            "Content-Type": "application/json",
            "Prefer": "resolution=merge-duplicates",
        }
        try:
            client = self._get_shared_http_client()
            client.post(
                f"{self._supabase_url}/rest/v1/worker_machines",
                json=payload,
                headers=headers,
                timeout=5,
            )
        except Exception as exc:
            print(f"[worker_hub] WARN: Supabase worker_machines sync skipped: {exc}")
