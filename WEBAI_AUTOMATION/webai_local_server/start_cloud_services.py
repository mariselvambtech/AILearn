"""
Cloud Run Multi-Service Entrypoint for WebAI Local Server & Dashboard.

Launches the AI WebSocket Brain (`webai_local_server.local_webai_server_guided`)
on `0.0.0.0:8765` in the background and runs the Dashboard FastAPI Server
(`webai_dashboard.dashboard_server`) on `0.0.0.0:${PORT:-8080}` in the
foreground, forwarding termination signals cleanly.
"""
from __future__ import annotations

import os
import signal
import subprocess
import sys
from pathlib import Path
from typing import Dict, Optional, Tuple


LOCAL_SERVER_DIR = Path(__file__).resolve().parent
REPO_ROOT = LOCAL_SERVER_DIR.parent
PLAYWRIGHT_DIR = REPO_ROOT / "webai_playwright_python"


def build_service_environments() -> Tuple[Dict[str, str], Dict[str, str]]:
    """
    Build isolated environment dictionaries for the AI WebSocket Brain and Dashboard.

    Returns:
        Tuple of `(ai_env, dashboard_env)`.
    """
    base_env = os.environ.copy()
    existing_pp = base_env.get("PYTHONPATH", "")
    path_parts = [str(LOCAL_SERVER_DIR), str(PLAYWRIGHT_DIR)]
    if existing_pp:
        path_parts.append(existing_pp)
    combined_pp = os.pathsep.join(path_parts)

    ai_env = dict(base_env)
    ai_env["PYTHONPATH"] = combined_pp
    ai_env["HOST"] = "0.0.0.0"
    ai_env["PORT"] = os.getenv("AI_SERVER_PORT", "8765")

    dash_env = dict(base_env)
    dash_env["PYTHONPATH"] = combined_pp
    dash_env["DASHBOARD_HOST"] = "0.0.0.0"
    dash_env["DASHBOARD_PORT"] = os.getenv("PORT", "8080")
    dash_env.setdefault("AI_SERVER_HOST", "127.0.0.1")
    dash_env.setdefault("AI_SERVER_PORT", "8765")

    return ai_env, dash_env


def _terminate_process(proc: Optional[subprocess.Popen], name: str) -> None:
    """Gracefully stop a child subprocess with SIGTERM, escalating to kill on timeout."""
    if proc is None or proc.poll() is not None:
        return
    print(f"[start_cloud_services] Stopping {name} (pid={proc.pid})...")
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def main() -> int:
    """Start AI Brain in background and Dashboard server in foreground with signal forwarding."""
    ai_env, dash_env = build_service_environments()

    print(f"[start_cloud_services] Starting AI WebSocket Server on {ai_env['HOST']}:{ai_env['PORT']}...")
    ai_proc = subprocess.Popen(
        [sys.executable, "-m", "webai_local_server.local_webai_server_guided"],
        cwd=str(LOCAL_SERVER_DIR),
        env=ai_env,
    )

    print(
        f"[start_cloud_services] Starting Dashboard Server on "
        f"{dash_env['DASHBOARD_HOST']}:{dash_env['DASHBOARD_PORT']}..."
    )
    dash_proc = subprocess.Popen(
        [sys.executable, "-m", "webai_dashboard.dashboard_server"],
        cwd=str(LOCAL_SERVER_DIR),
        env=dash_env,
    )

    def _handle_signal(signum: int, _frame: object) -> None:
        print(f"[start_cloud_services] Received signal {signum}; shutting down services...")
        _terminate_process(dash_proc, "dashboard_server")
        _terminate_process(ai_proc, "local_webai_server_guided")
        sys.exit(0)

    signal.signal(signal.SIGINT, _handle_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _handle_signal)

    try:
        return dash_proc.wait()
    finally:
        _terminate_process(dash_proc, "dashboard_server")
        _terminate_process(ai_proc, "local_webai_server_guided")


if __name__ == "__main__":
    sys.exit(main())
