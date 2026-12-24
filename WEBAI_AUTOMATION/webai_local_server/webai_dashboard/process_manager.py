"""
Playback subprocess lifecycle manager for the WebAI dashboard server.

The dashboard triggers browser automations by spawning
`run_from_task_txt_guided.py` as a background subprocess. This module tracks
those processes in a thread-safe registry, reports their live status to the
front-end, and via a daemon watcher thread finalizes the execution record
(`PUT /executions/{id}`) when playback exits. This closes the historical gap
where CLI-triggered executions stayed in running status forever.

It also provides a stale-execution reconciler that sweeps orphan RUNNING rows
on startup and during polling, marking them FAILED when their subprocess is
no longer active.
"""
from collections import deque
import json
import re
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Deque, Dict, List, Optional, Union

import requests


class PlaybackRun:
    """State snapshot and live log buffer for a single spawned playback subprocess."""

    def __init__(self, run_id: int, automation_id: int,
                 execution_id: Optional[int], process: subprocess.Popen,
                 env_run_id: Optional[str] = None) -> None:
        self.run_id = run_id
        self.automation_id = automation_id
        self.execution_id = execution_id
        self.process = process
        self.started_at = datetime.now(timezone.utc)
        self.finished_at: Optional[datetime] = None
        self.returncode: Optional[int] = None
        self.logs: Deque[Dict[str, object]] = deque(maxlen=400)
        self.stop_requested: bool = False
        self.env_run_id: str = env_run_id or str(run_id)

    def append_log(self, text: str, level: Optional[str] = None) -> Dict[str, object]:
        """Append a subprocess output line stamped with relative elapsed seconds."""
        cleaned = (text or "").rstrip("\r\n")
        offset = round(max(0.0, (datetime.now(timezone.utc) - self.started_at).total_seconds()), 2)
        resolved = level
        if not resolved:
            lowered = cleaned.lower()
            if any(tok in lowered for tok in ("traceback", "[error]", "error:", "failed")):
                resolved = "ERROR"
            elif "warn" in lowered:
                resolved = "WARN"
            else:
                resolved = "INFO"
        entry: Dict[str, object] = {"offset_sec": offset, "level": resolved, "text": cleaned}
        self.logs.append(entry)
        return entry

    @property
    def elapsed_sec(self) -> float:
        """Elapsed wall-clock runtime in seconds."""
        end = self.finished_at or datetime.now(timezone.utc)
        return round(max(0.0, (end - self.started_at).total_seconds()), 2)

    @property
    def status(self) -> str:
        """Live run status: running, stopped, success, or failed."""
        rc = self.process.poll()
        if rc is None:
            return "running"
        if self.stop_requested:
            return "stopped"
        return "success" if rc == 0 else "failed"

    def to_dict(self) -> Dict[str, object]:
        """Serialize the run state for JSON API responses."""
        return {
            "run_id": self.run_id,
            "automation_id": self.automation_id,
            "execution_id": self.execution_id,
            "status": self.status,
            "started_at": self.started_at.isoformat(),
            "finished_at": self.finished_at.isoformat() if self.finished_at else None,
            "returncode": self.returncode,
            "elapsed_sec": self.elapsed_sec,
            "logs_count": len(self.logs),
            "stop_requested": self.stop_requested,
            "env_run_id": self.env_run_id,
            "machine_id": "cloud_run",
        }


class RemotePlaybackRun:
    """State snapshot and live log buffer for a run executed on a remote worker agent."""

    def __init__(
        self,
        run_id: int,
        automation_id: int,
        execution_id: Optional[int],
        machine_id: str,
        env_run_id: Optional[str] = None,
        task_summary: Optional[str] = None,
    ) -> None:
        self.run_id = run_id
        self.automation_id = automation_id
        self.execution_id = execution_id
        self.machine_id = machine_id
        self.started_at = datetime.now(timezone.utc)
        self.finished_at: Optional[datetime] = None
        self.returncode: Optional[int] = None
        self.logs: Deque[Dict[str, object]] = deque(maxlen=400)
        self.stop_requested: bool = False
        self.env_run_id: str = env_run_id or str(run_id)
        self.task_summary: Optional[str] = task_summary
        self._status: str = "running"

    def append_log(self, text: str, level: Optional[str] = None, offset_sec: Optional[float] = None) -> Dict[str, object]:
        """Append a remote worker output line stamped with relative elapsed seconds."""
        cleaned = (text or "").rstrip("\r\n")
        offset = (
            round(max(0.0, float(offset_sec)), 2)
            if offset_sec is not None
            else round(max(0.0, (datetime.now(timezone.utc) - self.started_at).total_seconds()), 2)
        )
        resolved = level
        if not resolved:
            lowered = cleaned.lower()
            if any(tok in lowered for tok in ("traceback", "[error]", "error:", "failed")):
                resolved = "ERROR"
            elif "warn" in lowered:
                resolved = "WARN"
            else:
                resolved = "INFO"
        entry: Dict[str, object] = {"offset_sec": offset, "level": resolved, "text": cleaned}
        self.logs.append(entry)
        return entry

    @property
    def elapsed_sec(self) -> float:
        """Elapsed wall-clock runtime in seconds."""
        end = self.finished_at or datetime.now(timezone.utc)
        return round(max(0.0, (end - self.started_at).total_seconds()), 2)

    @property
    def status(self) -> str:
        """Live run status: running, stopped, success, or failed."""
        if self._status == "running" and self.stop_requested and self.finished_at is not None:
            return "stopped"
        return self._status

    def mark_finished(self, status: Optional[str] = None, returncode: Optional[int] = None) -> None:
        """Finalize remote run status and timestamps."""
        if self.finished_at is None:
            self.finished_at = datetime.now(timezone.utc)
        if returncode is not None:
            self.returncode = int(returncode)
        elif self.returncode is None:
            self.returncode = 0 if status == "success" else 1

        if self.stop_requested or status == "stopped":
            self._status = "stopped"
        elif status in ("success", "failed"):
            self._status = status
        else:
            self._status = "success" if self.returncode == 0 else "failed"

    def to_dict(self) -> Dict[str, object]:
        """Serialize the remote run state for JSON API responses."""
        payload: Dict[str, object] = {
            "run_id": self.run_id,
            "automation_id": self.automation_id,
            "execution_id": self.execution_id,
            "status": self.status,
            "started_at": self.started_at.isoformat(),
            "finished_at": self.finished_at.isoformat() if self.finished_at else None,
            "returncode": self.returncode,
            "elapsed_sec": self.elapsed_sec,
            "logs_count": len(self.logs),
            "stop_requested": self.stop_requested,
            "env_run_id": self.env_run_id,
            "machine_id": self.machine_id,
        }
        if self.task_summary:
            payload["task_summary"] = self.task_summary
            payload["automation_name"] = self.task_summary
        return payload


RunRecord = Union[PlaybackRun, RemotePlaybackRun]


class PlaybackProcessManager:
    """Thread-safe registry of playback subprocesses spawned by the dashboard."""

    _RUN_ID_PATTERN = re.compile(r"(?:^|[/\\])run_(\d+)(?:_|\.|$)")

    def __init__(
        self,
        initial_next_run_id: Optional[int] = None,
        min_run_id_resolver: Optional[Callable[[], int]] = None,
    ) -> None:
        self._runs: Dict[int, RunRecord] = {}
        self._lock = threading.Lock()
        ts_floor = max(2, int(time.time() * 1000) % 10_000_000)
        self._next_run_id: int = max(2, int(initial_next_run_id or ts_floor))
        self._min_run_id_resolver = min_run_id_resolver
        self._artifacts_client_dir: Optional[Path] = None
        self._storage_getter: Optional[Callable[[], Any]] = None

    def set_min_run_id_resolver(self, resolver: Callable[[], int]) -> None:
        """Configure a callback invoked outside lock to refresh minimum run_id floor."""
        self._min_run_id_resolver = resolver

    def set_artifacts_context(
        self,
        client_dir: Path,
        storage_getter: Optional[Callable[[], Any]] = None,
    ) -> None:
        """Configure artifact directory and optional storage getter for persisted run logs."""
        self._artifacts_client_dir = Path(client_dir)
        self._storage_getter = storage_getter

    def sync_next_run_id(
        self,
        client_dir: Optional[Path] = None,
        storage_adapter: Optional[Any] = None,
    ) -> int:
        """
        Scan local recordings/ and optional GCS bucket for existing ``run_<id>``
        artifacts so ``_next_run_id`` is strictly greater than any historical run ID.
        """
        max_existing = 0
        candidates: List[str] = []

        if client_dir is not None:
            rec_dir = Path(client_dir) / "recordings"
            if rec_dir.exists():
                for path in rec_dir.iterdir():
                    if path.is_file():
                        candidates.append(path.name)

        if storage_adapter is not None and getattr(storage_adapter, "backend", "local") == "gcs":
            try:
                candidates.extend(storage_adapter.list_files("recordings/") or [])
            except Exception:
                pass

        for item in candidates:
            match = self._RUN_ID_PATTERN.search(str(item))
            if match:
                try:
                    val = int(match.group(1))
                    if val > max_existing:
                        max_existing = val
                except ValueError:
                    pass

        with self._lock:
            if max_existing >= self._next_run_id:
                self._next_run_id = max_existing + 1
            return self._next_run_id

    def reserve_run_id(self) -> int:
        """Reserve a unique monotonically increasing run_id for local or remote runs."""
        resolved_floor = 0
        if self._min_run_id_resolver is not None:
            try:
                resolved_floor = int(self._min_run_id_resolver() or 0)
            except Exception:
                resolved_floor = 0

        with self._lock:
            if resolved_floor > self._next_run_id:
                self._next_run_id = resolved_floor
            run_id = self._next_run_id
            self._next_run_id += 1
            return run_id

    def register_remote_run(
        self,
        *,
        run_id: int,
        automation_id: int,
        execution_id: Optional[int],
        machine_id: str,
        task_summary: Optional[str] = None,
    ) -> RemotePlaybackRun:
        """Register a run dispatched to a remote worker agent."""
        run = RemotePlaybackRun(
            run_id=run_id,
            automation_id=automation_id,
            execution_id=execution_id,
            machine_id=machine_id,
            task_summary=task_summary,
        )
        with self._lock:
            self._runs[run.run_id] = run
        return run

    def complete_remote_run(
        self,
        run_id: int,
        *,
        status: Optional[str] = None,
        returncode: Optional[int] = None,
        api_url: str = "",
        api_key: str = "",
        error_message: Optional[str] = None,
    ) -> Optional[RemotePlaybackRun]:
        """Finalize a remote run, persist captured logs, and finalize API execution asynchronously."""
        run = self.get_run(run_id)
        if not isinstance(run, RemotePlaybackRun):
            return None
        if error_message and run.status == "running":
            run.append_log(error_message, level="ERROR")
        run.mark_finished(status=status, returncode=returncode)
        self._persist_run_logs(run)
        if run.execution_id is not None and api_url and api_key:
            threading.Thread(
                target=self._finalize_execution,
                args=(run, api_url, api_key),
                daemon=True,
                name=f"remote-finalize-{run.run_id}",
            ).start()
        return run

    def spawn(self, *, automation_id: int, execution_id: Optional[int],
              python_exe: Path, script: str, cwd: Path, env: Dict[str, str],
              api_url: str, api_key: str) -> PlaybackRun:
        """Spawn a playback subprocess with live stdout/stderr streaming and watcher."""
        run_id = self.reserve_run_id()

        child_env = dict(env)
        child_env["WEBAI_RUN_ID"] = str(run_id)
        child_env.setdefault("PYTHONUNBUFFERED", "1")
        child_env.setdefault("PYTHONIOENCODING", "utf-8:replace")

        process = subprocess.Popen(
            [str(python_exe), script],
            cwd=str(cwd),
            env=child_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )

        run = PlaybackRun(
            run_id,
            automation_id,
            execution_id,
            process,
            env_run_id=child_env["WEBAI_RUN_ID"],
        )
        with self._lock:
            self._runs[run.run_id] = run

        log_reader = threading.Thread(
            target=self._stream_logs,
            args=(run,),
            daemon=True,
            name=f"playback-logs-{run.run_id}",
        )
        log_reader.start()

        watcher = threading.Thread(
            target=self._watch,
            args=(run, api_url, api_key, log_reader),
            daemon=True,
            name=f"playback-watch-{run.run_id}",
        )
        watcher.start()
        return run

    def get_run(self, run_id: int) -> Optional[RunRecord]:
        """Look up a tracked run (local or remote) by its dashboard run ID."""
        with self._lock:
            return self._runs.get(run_id)

    def stop_run(self, run_id: int) -> Optional[RunRecord]:
        """Terminate an active subprocess cleanly or mark a remote run for cancellation."""
        run = self.get_run(run_id)
        if not run:
            return None
        if isinstance(run, RemotePlaybackRun):
            if run.status == "running":
                run.stop_requested = True
                run.append_log("Stop requested via WebAI Orchestrator (sent to remote worker)", level="WARN")
            return run
        if run.process.poll() is None:
            run.stop_requested = True
            run.append_log("Stop requested via WebAI Orchestrator", level="WARN")
            try:
                run.process.terminate()
                run.process.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                run.process.kill()
                run.process.wait(timeout=2.0)
            except Exception as exc:
                run.append_log(f"Process stop warning: {exc}", level="WARN")
            if run.returncode is None:
                run.returncode = run.process.poll()
            if run.finished_at is None:
                run.finished_at = datetime.now(timezone.utc)
        return run

    def list_runs(self) -> List[RunRecord]:
        """Return snapshots of all tracked runs (active and finished)."""
        with self._lock:
            return list(self._runs.values())

    def get_by_execution(self, execution_id: int) -> Optional[RunRecord]:
        """Look up a tracked run by its database execution ID."""
        with self._lock:
            for run in self._runs.values():
                if run.execution_id == execution_id:
                    return run
        return None

    def has_active_runs(self) -> bool:
        """Return True while at least one playback subprocess is still alive."""
        return any(run.status == "running" for run in self.list_runs())

    def active_execution_ids(self) -> List[int]:
        """Return execution IDs of all currently-running playback subprocesses."""
        with self._lock:
            return [run.execution_id for run in self._runs.values()
                    if run.execution_id is not None and run.status == "running"]

    def reconcile_stale_executions(self, api_url: str, api_key: str,
                                   limit: int = 200) -> int:
        """
        Mark orphan RUNNING executions as FAILED.

        Historical executions stay stuck in RUNNING forever when their
        subprocess exited without finalizing the status. This sweeper fetches
        recent executions, finds ones still marked RUNNING that are not tracked
        by this process manager, and calls PUT /executions/{id}?status=failed.

        Args:
            api_url: Base URL of the WebAI API server.
            api_key: X-API-Key with permission to list/update executions.
            limit: How many recent executions to inspect (default 200).

        Returns:
            The number of orphan executions reconciled to FAILED.
        """
        try:
            resp = requests.get(
                f"{api_url}/executions",
                headers={"X-API-Key": api_key},
                params={"limit": limit},
                timeout=15,
            )
        except requests.RequestException as exc:
            print(f"[WARN] Reconcile: could not fetch executions: {exc}")
            return 0

        if resp.status_code != 200:
            print(f"[WARN] Reconcile: upstream returned {resp.status_code}")
            return 0

        executions = resp.json() or []
        active_ids = set(self.active_execution_ids())
        reconciled = 0

        for execution in executions:
            exec_id = execution.get("id")
            status = (execution.get("status") or "").lower()
            live = (execution.get("live_status") or "").lower()

            if exec_id in active_ids:
                continue
            if status != "running":
                continue
            if live == "running":
                continue

            try:
                put_resp = requests.put(
                    f"{api_url}/executions/{exec_id}",
                    params={
                        "status": "failed",
                        "error_message": "Reconciled by dashboard sweeper: process no longer active",
                    },
                    headers={"X-API-Key": api_key},
                    timeout=10,
                )
                if put_resp.status_code == 200:
                    reconciled += 1
                    print(f"[INFO] Reconcile: execution {exec_id} marked FAILED")
            except requests.RequestException as exc:
                print(f"[WARN] Reconcile: failed to update execution {exec_id}: {exc}")

        if reconciled:
            print(f"[INFO] Reconcile: {reconciled} orphan execution(s) finalized")
        return reconciled

    def _stream_logs(self, run: PlaybackRun) -> None:
        """Continuously read combined stdout/stderr from subprocess into run.logs."""
        stream = getattr(run.process, "stdout", None)
        if stream is None:
            return
        try:
            for line in iter(stream.readline, ""):
                cleaned = line.rstrip("\r\n")
                if not cleaned:
                    continue
                run.append_log(cleaned)
                print(f"[run-{run.run_id}] {cleaned}", flush=True)
        except Exception:
            pass
        finally:
            try:
                stream.close()
            except Exception:
                pass

    def _persist_run_logs(self, run: RunRecord) -> None:
        """Persist captured timestamped logs and elapsed duration (plus fallback output JSON) to disk and GCS."""
        if self._artifacts_client_dir is None:
            return
        rel_logs = f"recordings/run_{run.run_id}_logs.json"
        rel_output = f"recordings/run_{run.run_id}_output.json"
        task_summary = getattr(run, "task_summary", None)
        payload: Dict[str, Any] = {
            "run_id": run.run_id,
            "automation_id": run.automation_id,
            "execution_id": run.execution_id,
            "status": run.status,
            "elapsed_sec": run.elapsed_sec,
            "logs": list(run.logs),
        }

        def _build_fallback_output() -> Dict[str, Any]:
            return {
                "run_id": run.run_id,
                "automation_id": run.automation_id,
                "execution_id": run.execution_id,
                "task_summary": task_summary,
                "saved_at": (run.finished_at or datetime.now(timezone.utc)).isoformat(),
                "result": {
                    "success": run.status == "success",
                    "summary": task_summary or f"Run {run.status}",
                },
                "extracted_data": None,
                "error_traceback": None,
                "export_file": None,
                "logs": payload["logs"],
                "elapsed_sec": payload["elapsed_sec"],
            }

        def _merge_output(out_obj: Dict[str, Any]) -> Dict[str, Any]:
            out_obj["logs"] = payload["logs"]
            out_obj["elapsed_sec"] = payload["elapsed_sec"]
            out_obj.setdefault("automation_id", run.automation_id)
            if out_obj.get("execution_id") is None and run.execution_id is not None:
                out_obj["execution_id"] = run.execution_id
            if task_summary and not out_obj.get("task_summary"):
                out_obj["task_summary"] = task_summary
            return out_obj

        try:
            local_logs = self._artifacts_client_dir / rel_logs
            local_logs.parent.mkdir(parents=True, exist_ok=True)
            local_logs.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

            local_out = self._artifacts_client_dir / rel_output
            out_obj: Optional[Dict[str, Any]] = None
            if local_out.exists():
                try:
                    parsed = json.loads(local_out.read_text(encoding="utf-8"))
                    if isinstance(parsed, dict):
                        out_obj = _merge_output(parsed)
                except Exception:
                    out_obj = None
            elif run.status != "running":
                out_obj = _build_fallback_output()

            if out_obj is not None:
                local_out.write_text(json.dumps(out_obj, indent=2, default=str, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

        if self._storage_getter is not None:
            try:
                adapter = self._storage_getter()
                if adapter is not None and getattr(adapter, "backend", "local") == "gcs":
                    adapter.save_json(rel_logs, payload)
                    try:
                        raw_out = adapter.load_json(rel_output)
                        if isinstance(raw_out, dict):
                            adapter.save_json(rel_output, _merge_output(raw_out))
                        elif run.status != "running":
                            adapter.save_json(rel_output, _build_fallback_output())
                    except Exception:
                        pass
            except Exception:
                pass

    def _watch(
        self,
        run: PlaybackRun,
        api_url: str,
        api_key: str,
        log_reader: Optional[threading.Thread] = None,
    ) -> None:
        """Daemon watcher: block until subprocess exits, drain logs, persist, then finalize."""
        run.returncode = run.process.wait()
        run.finished_at = datetime.now(timezone.utc)
        if log_reader is not None:
            log_reader.join(timeout=1.5)
        self._persist_run_logs(run)
        if run.execution_id is not None:
            self._finalize_execution(run, api_url, api_key)

    def _finalize_execution(self, run: RunRecord, api_url: str, api_key: str) -> None:
        """Report the final run status to the API server and append an audit log."""
        if run.stop_requested:
            final_status = "failed"
        else:
            final_status = "success" if run.returncode == 0 else "failed"
        params: Dict[str, object] = {"status": final_status}
        if run.stop_requested:
            params["error_message"] = "Stopped by user via WebAI Orchestrator"
        elif run.returncode != 0:
            params["error_message"] = f"Playback process exited with code {run.returncode}"

        try:
            requests.put(
                f"{api_url}/executions/{run.execution_id}",
                params=params,
                headers={"X-API-Key": api_key},
                timeout=10,
            )
        except requests.RequestException as exc:
            print(f"[WARN] Failed to finalize execution {run.execution_id}: {exc}")
            return

        try:
            requests.post(
                f"{api_url}/logs/batch",
                json={
                    "execution_id": run.execution_id,
                    "logs": [{
                        "timestamp": datetime.now().isoformat(),
                        "level": "INFO" if run.returncode == 0 else "ERROR",
                        "source": "api",
                        "message": f"Dashboard playback finished with status '{final_status}' (exit code {run.returncode})",
                        "metadata": {
                            "run_id": run.run_id,
                            "automation_id": run.automation_id,
                            "returncode": run.returncode,
                        },
                    }],
                },
                headers={"X-API-Key": api_key},
                timeout=5,
            )
        except requests.RequestException as exc:
            print(f"[WARN] Failed to log finalization for execution {run.execution_id}: {exc}")