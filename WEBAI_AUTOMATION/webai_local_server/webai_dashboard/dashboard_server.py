"""
WebAI Dashboard Server — web UI + orchestration API.

This FastAPI server is the fourth tier of the WebAI platform: it serves the
front-end dashboard (static SPA) and exposes an orchestration API that lets
users run and import database-backed automations without touching a terminal.

It replaces the interactive CLI flows of:
  - `run_from_database.py`   -> POST /api/automations/run
  - `import_to_database.py`  -> POST /api/automations/import (+ auth modals)

The dashboard never talks to MSSQL directly; it proxies authenticated calls
to the existing API server (port 8000) and owns the Playwright playback
subprocess lifecycle via `PlaybackProcessManager`.

Run with:
    cd webai_local_server
    python -m webai_dashboard.dashboard_server
"""
import asyncio
import base64
from collections import defaultdict, deque
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple

import httpx
import requests
import uvicorn
import websockets
from dotenv import load_dotenv
from fastapi import Body, Depends, FastAPI, File, Form, Header, HTTPException, Request, Response, UploadFile, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from webai_dashboard import security_scanner, upgrade_checker
from webai_dashboard.process_manager import PlaybackProcessManager, RemotePlaybackRun
from webai_dashboard.worker_hub import WorkerRegistry

# ---------------------------------------------------------------------------
# Paths & configuration
# ---------------------------------------------------------------------------

PACKAGE_DIR = Path(__file__).resolve().parent          # webai_dashboard/
REPO_ROOT = PACKAGE_DIR.parent.parent                  # repository root
CLIENT_DIR = REPO_ROOT / "webai_playwright_python"     # Playwright client dir
STATIC_DIR = PACKAGE_DIR / "static"                    # front-end assets
PLAYBACK_SCRIPT = "run_from_task_txt_guided.py"        # guided playback entry
VENV_PYTHON = CLIENT_DIR / ".venv" / "Scripts" / "python.exe"

if str(CLIENT_DIR) not in sys.path:
    sys.path.insert(0, str(CLIENT_DIR))

from webai_playwright.storage_adapter import StorageAdapter, get_storage_adapter

load_dotenv()
load_dotenv(PACKAGE_DIR.parent / ".env", override=False)
load_dotenv(REPO_ROOT / "webai_api_server" / ".env", override=False)

API_URL = os.getenv("WEBAI_API_URL", "http://localhost:8000")
OLLAMA_URL = os.getenv("WEBAI_OLLAMA_URL", "http://localhost:11434")
AI_SERVER_HOST = os.getenv("AI_SERVER_HOST", "localhost")
AI_SERVER_PORT = int(os.getenv("AI_SERVER_PORT", "8765"))
DASHBOARD_HOST = os.getenv("DASHBOARD_HOST", "127.0.0.1")
DASHBOARD_PORT = int(os.getenv("DASHBOARD_PORT", "8080"))
SUPABASE_URL = os.getenv("SUPABASE_URL", "")
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY", "")

# ---------------------------------------------------------------------------
# App setup
# ---------------------------------------------------------------------------

app = FastAPI(
    title="WebAI Dashboard Server",
    description="Web UI + orchestration API for running WebAI automations without a terminal",
    version="1.0.0",
)

_DEFAULT_CORS_ORIGINS = (
    "http://localhost:8080,"
    "http://127.0.0.1:8080,"
    "https://webai-dashboard-brain-121130827270.asia-south1.run.app"
)


def _parse_cors_origins(raw: Optional[str]) -> Tuple[List[str], bool]:
    """Parse comma-separated CORS origins and disable credentials if '*' is present."""
    text = raw if raw is not None and raw.strip() else _DEFAULT_CORS_ORIGINS
    origins = [origin.strip() for origin in text.split(",") if origin.strip()]
    if not origins:
        origins = [origin.strip() for origin in _DEFAULT_CORS_ORIGINS.split(",") if origin.strip()]
    return origins, ("*" not in origins)


_cors_origins, _cors_allow_credentials = _parse_cors_origins(os.getenv("CORS_ORIGINS"))

# Restrict cross-origin access to configured dashboard origins
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=_cors_allow_credentials,
    allow_methods=["*"],
    allow_headers=["*"],
)

process_manager = PlaybackProcessManager()
worker_hub = WorkerRegistry()
_remote_run_api_keys: Dict[int, str] = {}
DEFAULT_REMOTE_MAX_STEPS = 25


class _SlidingWindowRateLimiter:
    """Lightweight in-memory sliding-window rate limiter keyed by (bucket, client_ip)."""

    def __init__(self, window_sec: float = 60.0) -> None:
        self._window_sec = float(window_sec)
        self._events: Dict[Tuple[str, str], Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, bucket: str, client_ip: str, limit: int) -> None:
        """Raise HTTP 429 when requests in the current sliding window exceed limit."""
        now = time.monotonic()
        key = (bucket, client_ip or "unknown")
        with self._lock:
            dq = self._events[key]
            cutoff = now - self._window_sec
            while dq and dq[0] < cutoff:
                dq.popleft()
            if len(dq) >= limit:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Rate limit exceeded. Please retry shortly.",
                )
            dq.append(now)

    def reset(self) -> None:
        """Clear all tracked rate-limit buckets (used by automated tests)."""
        with self._lock:
            self._events.clear()


_rate_limiter = _SlidingWindowRateLimiter(window_sec=60.0)


def _client_ip_from_request(req: Optional[Request]) -> str:
    """Extract caller IP address safely from FastAPI Request."""
    if req is None or req.client is None:
        return "local"
    return req.client.host or "local"


def _sanitize_start_url(url: Optional[str]) -> str:
    """Trim whitespace and trailing punctuation from user-supplied URLs."""
    return (url or "").strip().rstrip(",; ")


# ---------------------------------------------------------------------------
# Request/response models
# ---------------------------------------------------------------------------

class LoginPayload(BaseModel):
    """Credentials forwarded to the API server's /auth/login endpoint."""
    username: str
    password: str


class SSOLoginPayload(BaseModel):
    """Corporate LDAP / SSO credentials forwarded to Supabase Auth."""
    email: str
    password: str


class RegisterPayload(BaseModel):
    """Registration details forwarded to the API server's /auth/register endpoint."""
    username: str
    email: Optional[str] = None
    password: str


class RunRequest(BaseModel):
    """Payload for triggering an automation run from the dashboard."""
    automation_id: int
    target_machine_id: str = "cloud_run"


class AutonomousTaskRequest(BaseModel):
    """Payload for running a plain-English autonomous AI task from the dashboard."""
    task: str
    start_url: Optional[str] = None
    save_as_skill: Optional[str] = None
    target_machine_id: str = "cloud_run"


class RecordRequest(BaseModel):
    """Payload for starting a new interactive recording session from the dashboard."""
    name: str
    start_url: str
    description: Optional[str] = None


class RunResponse(BaseModel):
    """Result of a successfully dispatched automation run."""
    execution_id: Optional[int]
    run_id: int
    automation_id: int
    step_count: int
    status: str
    message: str
    machine_id: str = "cloud_run"


def sanitize_skill_filename(filename: Optional[str]) -> str:
    """Sanitize a skill filename using os.path.basename to guard against directory traversal."""
    if not filename:
        return "synthesized_skill.json"
    clean = os.path.basename(str(filename).replace("\\", "/")).strip()
    return clean or "synthesized_skill.json"


class SkillExecutePayload(BaseModel):
    """Payload for triggering dynamic execution of a synthesized AI skill."""
    skill_id: Optional[str] = "synthesized_skill"
    filename: str = "synthesized_skill.json"
    parameters: Optional[Dict[str, Any]] = None


# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------

def _require_api_key(x_api_key: Optional[str]) -> str:
    """
    Validate that the caller supplied an X-API-Key header.

    Args:
        x_api_key: Raw header value (may be None).

    Returns:
        The API key string.

    Raises:
        HTTPException: 401 when the header is missing or empty.
    """
    if not x_api_key or not x_api_key.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-API-Key header. Log in via the dashboard first.",
        )
    return x_api_key.strip()


_SUPABASE_TOKEN_CACHE_TTL_SEC = 60.0
_supabase_token_cache: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_supabase_token_cache_lock = threading.Lock()


def _is_test_mode() -> bool:
    """Return True only when running under pytest without forced production auth."""
    return bool(os.getenv("PYTEST_CURRENT_TEST")) and (
        os.getenv("WEBAI_ENFORCE_PRODUCTION_AUTH", "").strip().lower() not in ("1", "true", "yes")
    )


def _decode_jwt_claims(token: str) -> Dict[str, Any]:
    """Decode the JSON payload of a JWT for test-mode claim inspection."""
    parts = token.split(".")
    if len(parts) < 2:
        return {}
    payload_b64 = parts[1]
    padded = payload_b64 + "=" * (-len(payload_b64) % 4)
    try:
        raw = base64.urlsafe_b64decode(padded.encode("utf-8"))
        parsed = json.loads(raw.decode("utf-8"))
        return parsed if isinstance(parsed, dict) else {}
    except (ValueError, TypeError, json.JSONDecodeError, UnicodeDecodeError):
        return {}


def _extract_role_from_claims(claims: Dict[str, Any]) -> str:
    """Extract normalized RBAC role from Supabase user or JWT claims, defaulting to OPERATOR."""
    user_meta = claims.get("user_metadata") if isinstance(claims.get("user_metadata"), dict) else {}
    app_meta = claims.get("app_metadata") if isinstance(claims.get("app_metadata"), dict) else {}
    role = user_meta.get("role") or app_meta.get("role") or claims.get("role") or "OPERATOR"
    return str(role).strip().upper() or "OPERATOR"


def _verify_supabase_bearer_token(token: str) -> Optional[Dict[str, Any]]:
    """
    Verify a Bearer token against ``{SUPABASE_URL}/auth/v1/user`` with short TTL caching.

    Returns the verified Supabase user object dict, or ``None`` if Supabase is
    unconfigured, unreachable, or rejects the token.
    """
    clean_token = (token or "").strip()
    if not clean_token:
        return None

    token_key = hashlib.sha256(clean_token.encode("utf-8")).hexdigest()
    now = time.monotonic()
    with _supabase_token_cache_lock:
        cached = _supabase_token_cache.get(token_key)
        if cached is not None:
            expires_at, user_obj = cached
            if now < expires_at:
                return user_obj
            _supabase_token_cache.pop(token_key, None)

    supabase_url = (os.getenv("SUPABASE_URL") or SUPABASE_URL).strip().rstrip("/")
    supabase_anon_key = (os.getenv("SUPABASE_ANON_KEY") or SUPABASE_ANON_KEY).strip()
    if not supabase_url or not supabase_anon_key:
        return None

    try:
        resp = requests.get(
            f"{supabase_url}/auth/v1/user",
            headers={
                "apikey": supabase_anon_key,
                "Authorization": f"Bearer {clean_token}",
            },
            timeout=5,
        )
    except requests.RequestException as exc:
        print(f"[WARN] Supabase Bearer verification request failed: {exc}")
        return None

    if resp.status_code != 200:
        return None

    try:
        user_data = resp.json()
    except (ValueError, TypeError) as exc:
        print(f"[WARN] Supabase Bearer verification returned invalid JSON: {exc}")
        return None

    if not isinstance(user_data, dict):
        return None

    with _supabase_token_cache_lock:
        if len(_supabase_token_cache) >= 512:
            _supabase_token_cache.clear()
        _supabase_token_cache[token_key] = (time.monotonic() + _SUPABASE_TOKEN_CACHE_TTL_SEC, user_data)
    return user_data


def _resolve_user_role(
    x_user_role: Optional[str],
    authorization: Optional[str],
) -> str:
    """
    Resolve the caller's RBAC role safely.

    In non-test/production mode:
      - ``X-User-Role`` is ignored to prevent header spoofing.
      - ``Authorization: Bearer <token>`` is verified server-side via
        ``_verify_supabase_bearer_token()``; rejected tokens raise HTTP 401.
      - Without a Bearer token, legacy ``ADMIN`` fallback applies only when
        ``WEBAI_ALLOW_LEGACY_ADMIN_FALLBACK`` is truthy (default ``"false"``);
        otherwise it fails closed to ``"OPERATOR"``.

    In pytest test mode (``_is_test_mode()``), ``X-User-Role`` and unsigned JWT
    payloads remain supported for existing unit tests.
    """
    if not _is_test_mode():
        if authorization and authorization.lower().startswith("bearer "):
            token = authorization[7:].strip()
            user_data = _verify_supabase_bearer_token(token)
            if user_data is None:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Invalid or expired Bearer token.",
                )
            return _extract_role_from_claims(user_data)

        allow_legacy = os.getenv("WEBAI_ALLOW_LEGACY_ADMIN_FALLBACK", "false").strip().lower() in (
            "1",
            "true",
            "yes",
        )
        return "ADMIN" if allow_legacy else "OPERATOR"

    if x_user_role and x_user_role.strip():
        return x_user_role.strip().upper()

    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
        claims = _decode_jwt_claims(token)
        return _extract_role_from_claims(claims)

    return "ADMIN"


def require_role(allowed_roles: List[str]) -> Callable[..., str]:
    """
    FastAPI dependency enforcing RBAC roles (OPERATOR, DEVELOPER, ADMIN).

    Args:
        allowed_roles: List of role names permitted to access the endpoint.

    Returns:
        Dependency callable returning the verified/resolved role or raising HTTP 401/403.
    """
    normalized_allowed = {r.strip().upper() for r in allowed_roles}

    def _role_dependency(
        x_user_role: Optional[str] = Header(default=None),
        authorization: Optional[str] = Header(default=None),
    ) -> str:
        role = _resolve_user_role(x_user_role, authorization)
        if role not in normalized_allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{role}' is not authorized for this action. Required: {sorted(normalized_allowed)}",
            )
        return role

    return _role_dependency


def _safe_detail(response: requests.Response) -> Any:
    """
    Extract an error detail payload from an upstream API response.

    Args:
        response: The upstream `requests.Response`.

    Returns:
        Parsed JSON body when possible, otherwise truncated raw text.
    """
    try:
        return response.json()
    except ValueError:
        return response.text[:300]


def _proxy_get(path: str, api_key: str, params: Optional[Dict[str, Any]] = None) -> Any:
    """
    Proxy an authenticated GET request to the API server.

    Args:
        path: API server path (e.g. "/automations").
        api_key: Caller's X-API-Key.
        params: Optional query parameters.

    Returns:
        Parsed JSON response body.

    Raises:
        HTTPException: 502 when the API server is unreachable, or the upstream
            status code when it returns an error.
    """
    try:
        resp = requests.get(
            f"{API_URL}{path}",
            headers={"X-API-Key": api_key},
            params=params,
            timeout=15,
        )
    except requests.RequestException as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"API server unreachable at {API_URL}: {exc}",
        )
    if resp.status_code != 200:
        raise HTTPException(status_code=resp.status_code, detail=_safe_detail(resp))
    return resp.json()


def _probe_tcp(host: str, port: int, timeout: float = 1.5) -> bool:
    """Return True when a TCP connection to host:port succeeds."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _probe_ws(host: str, port: int, timeout: float = 2.0) -> bool:
    """
    Probe a WebSocket server by sending a minimal HTTP request.

    Unlike a raw TCP probe (which causes ``EOFError`` noise in the
    ``websockets`` server logs because it sends 0 bytes and closes),
    this sends a valid HTTP/1.1 request line so the server can respond
    with a proper HTTP status (e.g. 426 Upgrade Required) instead of
    logging a handshake failure.

    Args:
        host: WebSocket server hostname.
        port: WebSocket server port.
        timeout: Socket timeout in seconds.

    Returns:
        True when the server responds with any HTTP data.
    """
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            # Send a minimal HTTP/1.1 GET request. The websockets server
            # parses the request line successfully and responds with an HTTP
            # error (426 Upgrade Required) since this is not a valid WebSocket
            # upgrade request — a clean exchange with no error logging.
            sock.sendall(
                b"GET / HTTP/1.1\r\nHost: " + host.encode() + b"\r\n\r\n"
            )
            data = sock.recv(128)
            return bool(data)
    except OSError:
        return False


def _probe_http(url: str, timeout: float = 2.0) -> bool:
    """Return True when an HTTP GET to url returns any non-server-error status."""
    try:
        return requests.get(url, timeout=timeout).status_code < 500
    except requests.RequestException:
        return False


def validate_steps_payload(steps: Any) -> List[Dict[str, Any]]:
    """
    Validate an uploaded recording payload.

    Args:
        steps: Parsed JSON from the uploaded file.

    Returns:
        The steps list when valid.

    Raises:
        HTTPException: 422 when the payload is not a non-empty list of step
            objects each containing an "action" field.
    """
    if not isinstance(steps, list) or not steps:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Recording must be a non-empty JSON array of steps.",
        )
    for index, step in enumerate(steps):
        if not isinstance(step, dict) or "action" not in step:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Step {index} is invalid: each step must be an object with an 'action' field.",
            )
    return steps


def derive_base_url(steps: List[Dict[str, Any]]) -> Optional[str]:
    """
    Derive an automation's starting URL from its recorded steps.

    Args:
        steps: Validated recorded steps.

    Returns:
        The first http(s) URL found in the steps, or None.
    """
    for step in steps:
        url = step.get("url")
        if isinstance(url, str) and url.startswith(("http://", "https://")):
            return url
    return None


def build_task_text(automation_name: str, base_url: Optional[str]) -> str:
    """
    Build the `generated_task.txt` content consumed by the guided playback client.

    Guided mode follows the recorded steps, so the task text only needs to
    prime the starting URL and set generic success criteria.

    Args:
        automation_name: Name of the automation being run.
        base_url: Starting URL (first recorded URL), if any.

    Returns:
        Task text (multi-line string) to write into `generated_task.txt`.
    """
    lines: List[str] = []
    if base_url:
        lines.append(f"Open {base_url}")
    lines.append(f"Execute the recorded automation '{automation_name}' step by step.")
    lines.append("Finish with done only after verification.")
    return "\n".join(lines) + "\n"


def _resolve_recording_env(api_key: Optional[str] = None) -> Dict[str, str]:
    """Resolve runtime recording mode & retention days from /settings with env fallback."""
    rec_mode = os.getenv("WEBAI_RECORDING_MODE", "failed_only").strip().lower() or "failed_only"
    rec_days = os.getenv("WEBAI_RETENTION_DAYS", "7").strip() or "7"
    headers = {"X-API-Key": api_key} if api_key else {}
    try:
        resp = requests.get(f"{API_URL}/settings", headers=headers, timeout=1.5)
        if resp.status_code == 200:
            data = resp.json() or {}
            for item in data.get("settings") or []:
                if not isinstance(item, dict):
                    continue
                k, v = item.get("key"), item.get("value")
                if k == "job_recording_mode" and v:
                    rec_mode = str(v).strip().lower()
                elif k == "recording_retention_days" and v:
                    rec_days = str(v).strip()
    except Exception:
        pass
    ws_host = (AI_SERVER_HOST or "127.0.0.1").strip()
    if ws_host in ("", "0.0.0.0", "localhost"):
        ws_host = "127.0.0.1" if os.getenv("K_SERVICE") or AI_SERVER_HOST in ("", "0.0.0.0") else ws_host

    try:
        process_manager.sync_next_run_id(client_dir=CLIENT_DIR, storage_adapter=_get_dashboard_storage())
    except Exception:
        pass

    return {
        "WEBAI_RECORDING_MODE": rec_mode,
        "WEBAI_RETENTION_DAYS": rec_days,
        "WEBAI_RUN_ID": str(getattr(process_manager, "_next_run_id", 1)),
        "AI_SERVER_HOST": ws_host,
        "AI_SERVER_PORT": str(AI_SERVER_PORT),
        "WEBSOCKET_PROTOCOL": "ws",
        "WEBSOCKET_HOST": f"{ws_host}:{AI_SERVER_PORT}",
    }


def _select_playback_python() -> Path:
    """
    Choose the Python interpreter for the playback subprocess.

    Prefers the Playwright client virtual environment (which has Playwright
    installed); falls back to the interpreter running this dashboard.

    Returns:
        Path to the Python executable.
    """
    if VENV_PYTHON.exists():
        return VENV_PYTHON
    return Path(sys.executable)


def _flush_orchestration_logs(logs: List[Dict[str, Any]], execution_id: Optional[int], api_key: str) -> None:
    """
    Best-effort batch upload of dashboard orchestration logs to the API server.

    Mirrors the client-side logging behavior of `run_from_database.py` so
    dashboard-triggered runs keep the same audit trail. Never raises.

    Args:
        logs: Buffered log entries (cleared after the attempt).
        execution_id: Execution record to attach logs to (None skips upload).
        api_key: Caller's X-API-Key.
    """
    if not logs or execution_id is None:
        return
    try:
        requests.post(
            f"{API_URL}/logs/batch",
            json={"execution_id": execution_id, "logs": logs},
            headers={"X-API-Key": api_key},
            timeout=5,
        )
    except requests.RequestException as exc:
        print(f"[WARN] Dashboard log flush failed: {exc}")
    finally:
        logs.clear()


def _buffer_log(logs: List[Dict[str, Any]], level: str, message: str,
                metadata: Optional[Dict[str, Any]] = None) -> None:
    """Append one orchestration log entry to the buffer (source='api')."""
    logs.append({
        "timestamp": datetime.now().isoformat(),
        "level": level,
        "source": "api",
        "message": message,
        "metadata": metadata or {},
    })


# ---------------------------------------------------------------------------
# Health & auth endpoints
# ---------------------------------------------------------------------------

@app.get("/api/health")
async def dashboard_health() -> Dict[str, Any]:
    """
    Report the health of the dashboard itself and its upstream dependencies.

    Probes the API server (HTTP :8000), AI server (TCP :8765) and Ollama
    (HTTP :11434) so the front-end can show live status badges.
    """
    return {
        "dashboard": "online",
        "api_server": "online" if _probe_http(f"{API_URL}/health") else "offline",
        # Use _probe_ws (not _probe_tcp) so the websockets AI server gets a
        # valid HTTP request line and responds cleanly instead of logging
        # "EOFError: stream ends after 0 bytes" handshake failures.
        "ai_server": "online" if _probe_ws(AI_SERVER_HOST, AI_SERVER_PORT) else "offline",
        "ollama": "online" if _probe_http(f"{OLLAMA_URL}/api/tags") else "offline",
    }


@app.post("/api/auth/login")
async def login(payload: LoginPayload) -> Dict[str, Any]:
    """
    Proxy login to the API server and return the user's API key.

    The front-end stores the returned `api_key` in localStorage and sends it
    as the X-API-Key header on subsequent dashboard API calls. The dashboard
    itself never persists credentials.
    """
    try:
        resp = requests.post(
            f"{API_URL}/auth/login",
            json={"username": payload.username, "password": payload.password},
            timeout=15,
        )
    except requests.RequestException as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"API server unreachable at {API_URL}: {exc}",
        )
    if resp.status_code != 200:
        raise HTTPException(status_code=resp.status_code, detail=_safe_detail(resp))
    return resp.json()


@app.post("/api/auth/sso-login")
async def sso_login(payload: SSOLoginPayload) -> Dict[str, Any]:
    """
    Authenticate corporate LDAP / SSO users against Supabase Auth.

    Calls ``{SUPABASE_URL}/auth/v1/token?grant_type=password``, extracts
    ``user_metadata`` (``full_name``, ``role``, ``department``, ``ldap_dn``),
    maps an upstream API key (falling back to ``WEBAI_DEFAULT_API_KEY``),
    and returns the session payload with RBAC user metadata.
    """
    supabase_url = (os.getenv("SUPABASE_URL") or SUPABASE_URL).strip().rstrip("/")
    supabase_anon_key = (os.getenv("SUPABASE_ANON_KEY") or SUPABASE_ANON_KEY).strip()

    if not supabase_url or not supabase_anon_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase Auth is not configured (missing SUPABASE_URL or SUPABASE_ANON_KEY).",
        )

    try:
        resp = requests.post(
            f"{supabase_url}/auth/v1/token?grant_type=password",
            headers={
                "apikey": supabase_anon_key,
                "Content-Type": "application/json",
            },
            json={"email": payload.email, "password": payload.password},
            timeout=15,
        )
    except requests.RequestException as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Supabase Auth unreachable: {exc}",
        )

    if resp.status_code != 200:
        raise HTTPException(status_code=resp.status_code, detail=_safe_detail(resp))

    data = resp.json()
    user_obj = data.get("user") or {}
    meta = user_obj.get("user_metadata") or {}
    email = user_obj.get("email") or payload.email
    role = str(meta.get("role") or "OPERATOR").strip().upper()
    full_name = meta.get("full_name") or email.split("@")[0]
    department = meta.get("department") or "Operations"
    ldap_dn = meta.get("ldap_dn") or ""
    mapped_api_key = meta.get("api_key") or os.getenv("WEBAI_DEFAULT_API_KEY", "")

    return {
        "access_token": data.get("access_token"),
        "api_key": mapped_api_key,
        "user": {
            "email": email,
            "full_name": full_name,
            "role": role,
            "department": department,
            "ldap_dn": ldap_dn,
        },
    }


@app.post("/api/auth/register", status_code=status.HTTP_201_CREATED)
async def register(payload: RegisterPayload) -> Dict[str, Any]:
    """Proxy user registration to the API server."""
    try:
        resp = requests.post(
            f"{API_URL}/auth/register",
            json={
                "username": payload.username,
                "email": payload.email,
                "password": payload.password,
            },
            timeout=15,
        )
    except requests.RequestException as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"API server unreachable at {API_URL}: {exc}",
        )
    if resp.status_code not in (200, 201):
        raise HTTPException(status_code=resp.status_code, detail=_safe_detail(resp))
    return resp.json()


# ---------------------------------------------------------------------------
# AI Skill endpoints
# ---------------------------------------------------------------------------

def _get_dashboard_storage() -> StorageAdapter:
    """Return a StorageAdapter configured from runtime /settings or env fallback."""
    return get_storage_adapter(local_base_dir=CLIENT_DIR, api_url=API_URL)


process_manager.set_min_run_id_resolver(
    lambda: process_manager.sync_next_run_id(client_dir=CLIENT_DIR, storage_adapter=_get_dashboard_storage())
)
process_manager.set_artifacts_context(client_dir=CLIENT_DIR, storage_getter=_get_dashboard_storage)


@app.get("/api/skills")
async def list_skills() -> List[Dict[str, Any]]:
    """List all synthesized AI skills from local storage and GCS (when enabled)."""
    skills = []
    seen_names = set()

    candidate_files: List[Path] = []
    skills_dir = CLIENT_DIR / "skills"
    if skills_dir.is_dir():
        candidate_files.extend(sorted(skills_dir.glob("*.json")))

    # Check root directory for legacy synthesized_skill.json or *skill*.json
    default_file = CLIENT_DIR / "synthesized_skill.json"
    if default_file.exists() and default_file not in candidate_files:
        candidate_files.append(default_file)

    for root_skill in CLIENT_DIR.glob("*skill*.json"):
        if root_skill not in candidate_files:
            candidate_files.append(root_skill)

    for sf in candidate_files:
        try:
            data = json.loads(sf.read_text(encoding="utf-8"))
            if isinstance(data, dict) and ("parameterized_steps" in data or "skill_name" in data):
                name = (data.get("skill_name") or sf.stem).strip()
                name_key = name.lower()
                if name_key in seen_names:
                    # Safeguard 1: Deduplicate mirror file if skill already loaded from skills/
                    continue
                seen_names.add(name_key)

                skills.append({
                    "id": sf.stem,
                    "skill_name": name,
                    "description": data.get("description", ""),
                    "trigger_phrases": data.get("trigger_phrases", []),
                    "parameters_schema": data.get("parameters_schema", {}),
                    "step_count": len(data.get("parameterized_steps", [])),
                    "filename": sf.name,
                    "source_automation_id": data.get("source_automation_id")
                })
        except Exception:
            continue

    # Merge cloud-stored skills when storage_backend == "gcs"
    try:
        adapter = _get_dashboard_storage()
        if adapter.backend == "gcs":
            for blob_key in adapter.list_files("skills/"):
                if not blob_key.endswith(".json") or blob_key.endswith("skills_registry.json"):
                    continue
                try:
                    data = adapter.load_json(blob_key)
                    if not isinstance(data, dict) or ("parameterized_steps" not in data and "skill_name" not in data):
                        continue
                    stem = Path(blob_key).stem
                    name = (data.get("skill_name") or stem).strip()
                    name_key = name.lower()
                    if name_key in seen_names:
                        continue
                    seen_names.add(name_key)
                    skills.append({
                        "id": stem,
                        "skill_name": name,
                        "description": data.get("description", ""),
                        "trigger_phrases": data.get("trigger_phrases", []),
                        "parameters_schema": data.get("parameters_schema", {}),
                        "step_count": len(data.get("parameterized_steps", [])),
                        "filename": Path(blob_key).name,
                        "source_automation_id": data.get("source_automation_id"),
                    })
                except Exception:
                    continue
    except Exception:
        pass

    return skills


@app.post("/api/skills/execute")
async def execute_skill_endpoint(
    payload: SkillExecutePayload,
    x_api_key: Optional[str] = Header(default=None),
) -> Dict[str, Any]:
    """Execute a synthesized AI Skill asynchronously via SkillExecutor after API-key verification."""
    _require_api_key(x_api_key)
    # Safeguard 2: Sanitize filename against directory traversal
    clean_filename = sanitize_skill_filename(payload.filename)

    # Search in skills/ first, then root client dir
    skill_path = CLIENT_DIR / "skills" / clean_filename
    if not skill_path.exists():
        skill_path = CLIENT_DIR / clean_filename

    if not skill_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Skill file '{clean_filename}' not found."
        )

    venv_python = CLIENT_DIR / ".venv" / "Scripts" / "python.exe"
    if not venv_python.exists():
        venv_python = Path(sys.executable)

    params_json = json.dumps(payload.parameters or {})
    script_content = (
        f"import asyncio, json, sys\n"
        f"sys.path.insert(0, r'{CLIENT_DIR}')\n"
        f"from playwright.async_api import async_playwright\n"
        f"from webai_playwright.skill_executor import SkillExecutor, resolve_headless_mode\n"
        f"executor = SkillExecutor(r'{skill_path}')\n"
        f"async def run():\n"
        f"    async with async_playwright() as p:\n"
        f"        browser = await p.chromium.launch(headless=resolve_headless_mode())\n"
        f"        page = await browser.new_page()\n"
        f"        res = await executor.execute_skill(page, json.loads(r'''{params_json}'''))\n"
        f"        await browser.close()\n"
        f"        print('SKILL_RESULT:' + json.dumps(res))\n"
        f"asyncio.run(run())\n"
    )

    try:
        import subprocess
        env = {**os.environ, "PYTHONIOENCODING": "utf-8:replace", "PYTHONUTF8": "1"}
        proc = subprocess.run(
            [str(venv_python), "-c", script_content],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=600,
            cwd=str(CLIENT_DIR),
            env=env,
        )
        if proc.returncode != 0:
            err_msg = proc.stderr.strip() or proc.stdout.strip() or f"Exited with code {proc.returncode}"
            raise Exception(err_msg)

        for line in proc.stdout.splitlines():
            if line.startswith("SKILL_RESULT:"):
                return json.loads(line[13:])

        return {"status": "success", "message": "Skill executed successfully", "output": proc.stdout}

    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Skill execution failed: {exc}"
        )


@app.delete("/api/skills/{slug}", status_code=status.HTTP_200_OK)
async def delete_skill_endpoint(
    slug: str,
    _role: str = Depends(require_role(["ADMIN"])),
) -> Dict[str, Any]:
    """
    Delete a synthesized AI skill.
    
    Removes the skill JSON recipe, the recorded steps directory,
    and unregisters the skill from skills_registry.json.
    """
    # Strict validation to prevent directory traversal or malformed slugs
    if not slug or not re.match(r"^[a-zA-Z0-9_-]+$", slug):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid skill slug format.",
        )

    skills_dir = CLIENT_DIR / "skills"
    skill_file = skills_dir / f"{slug}.json"
    slug_dir = skills_dir / slug
    registry_file = skills_dir / "skills_registry.json"

    deleted = False

    # 1. Update skills_registry.json
    if registry_file.exists():
        try:
            registry_data = json.loads(registry_file.read_text(encoding="utf-8"))
            if isinstance(registry_data, list):
                original_len = len(registry_data)
                updated_data = [
                    entry for entry in registry_data
                    if entry.get("slug") != slug and entry.get("skill_file") != f"{slug}.json"
                ]
                if len(updated_data) != original_len:
                    deleted = True
                registry_file.write_text(
                    json.dumps(updated_data, indent=2, ensure_ascii=False),
                    encoding="utf-8",
                )
        except Exception:
            pass

    # 2. Delete skills/{slug}.json
    if skill_file.exists():
        try:
            os.remove(skill_file)
            deleted = True
        except OSError as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to delete skill file: {exc}",
            )

    # Check root client directory for legacy mirror if present
    legacy_file = CLIENT_DIR / f"{slug}.json"
    if legacy_file.exists():
        try:
            os.remove(legacy_file)
            deleted = True
        except OSError:
            pass

    # 3. Delete skills/{slug}/ directory
    if slug_dir.exists() and slug_dir.is_dir():
        try:
            shutil.rmtree(slug_dir, ignore_errors=True)
            deleted = True
        except OSError as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to delete skill directory: {exc}",
            )

    # 4. Delete from GCS if storage_backend == "gcs"
    try:
        adapter = _get_dashboard_storage()
        if adapter.backend == "gcs":
            if adapter.delete_file(f"skills/{slug}.json"):
                deleted = True
            if adapter.delete_file(f"{slug}.json"):
                deleted = True
    except Exception:
        pass

    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Skill '{slug}' not found.",
        )

    return {
        "success": True,
        "slug": slug,
        "message": f"Skill '{slug}' deleted successfully.",
    }


# ---------------------------------------------------------------------------
# Automation endpoints
# ---------------------------------------------------------------------------

@app.get("/api/automations")
async def list_automations(x_api_key: Optional[str] = Header(default=None)) -> Any:
    """List the caller's automations (dashboard card grid data source)."""
    api_key = _require_api_key(x_api_key)
    return _proxy_get("/automations", api_key)


@app.get("/api/automations/{automation_id}")
async def get_automation(automation_id: int,
                         x_api_key: Optional[str] = Header(default=None)) -> Any:
    """Fetch one automation including its recorded steps (View Steps modal)."""
    api_key = _require_api_key(x_api_key)
    return _proxy_get(f"/automations/{automation_id}", api_key)


@app.post("/api/automations/{automation_id}/synthesize", status_code=status.HTTP_200_OK)
async def synthesize_automation_skill(
    automation_id: int,
    x_api_key: Optional[str] = Header(default=None),
    _role: str = Depends(require_role(["DEVELOPER", "ADMIN"])),
) -> Dict[str, Any]:
    """
    Synthesize an AI Skill recipe from database automation steps.

    Spawns `dash_synthesize.py` as a subprocess inside the Playwright virtual
    environment to perform synthesis, preventing cross-environment dependency conflicts.

    Args:
        automation_id: Database ID of the automation to synthesize.
        x_api_key: Caller's X-API-Key header.

    Returns:
        Dict confirming status: {"status": "success"}.

    Raises:
        HTTPException: If authentication fails or the subprocess exits with an error.
    """
    api_key = x_api_key.strip() if (x_api_key and x_api_key.strip()) else os.getenv("WEBAI_API_KEY", "")
    if not api_key:
        api_key = _require_api_key(x_api_key)

    python_exe = _select_playback_python()
    env = {**os.environ, "PYTHONIOENCODING": "utf-8:replace", "PYTHONUTF8": "1"}
    if api_key:
        env["WEBAI_API_KEY"] = api_key
    env["WEBAI_API_URL"] = API_URL
    env["WEBAI_OLLAMA_URL"] = OLLAMA_URL

    try:
        subprocess.run(
            [str(python_exe), "dash_synthesize.py", "--id", str(automation_id)],
            cwd=CLIENT_DIR,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
            env=env,
        )
        return {"status": "success"}
    except subprocess.CalledProcessError as exc:
        err_detail = (exc.stderr or exc.stdout or str(exc)).strip()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Skill synthesis failed: {err_detail}",
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Skill synthesis failed: {exc}",
        )


@app.post("/api/automations/run", response_model=RunResponse)
async def run_automation_endpoint(request: RunRequest,
                                  http_request: Request,
                                  x_api_key: Optional[str] = Header(default=None)) -> RunResponse:
    """
    Trigger browser playback of a database-backed automation on Cloud Run or a remote worker.

    Args:
        request: Body containing `automation_id` and optional `target_machine_id`.
        http_request: Incoming HTTP request used for rate-limit attribution.
        x_api_key: Caller's X-API-Key header.

    Returns:
        RunResponse with the execution ID, internal run ID, machine_id, and step count.
    """
    _rate_limiter.check("dispatch", _client_ip_from_request(http_request), limit=60)
    api_key = _require_api_key(x_api_key)
    logs: List[Dict[str, Any]] = []
    target_machine_id = (request.target_machine_id or "cloud_run").strip() or "cloud_run"

    # Pre-flight: local playback client must exist when executing on Cloud Run
    if target_machine_id == "cloud_run":
        playback_path = CLIENT_DIR / PLAYBACK_SCRIPT
        if not playback_path.exists():
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Playback client not found at {playback_path}",
            )

    # 1) Fetch variable-substituted steps
    _buffer_log(logs, "INFO", f"Dashboard: fetching automation {request.automation_id}",
                {"automation_id": request.automation_id})
    try:
        resp = requests.get(
            f"{API_URL}/execute/{request.automation_id}/steps",
            headers={"X-API-Key": api_key},
            timeout=15,
        )
    except requests.RequestException as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"API server unreachable at {API_URL}: {exc}",
        )
    if resp.status_code != 200:
        raise HTTPException(status_code=resp.status_code, detail=_safe_detail(resp))

    payload = resp.json()
    steps = payload.get("steps") or []
    base_url = _sanitize_start_url(payload.get("base_url")) or None
    if not steps:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Automation {request.automation_id} has no steps to execute.",
        )
    _buffer_log(logs, "INFO", f"Fetched {len(steps)} steps",
                {"step_count": len(steps), "base_url": base_url})

    # Fetch the automation name (used for the generated task file); tolerate failure
    automation_name = f"Automation {request.automation_id}"
    try:
        meta = _proxy_get(f"/automations/{request.automation_id}", api_key)
        automation_name = meta.get("name") or automation_name
        if not base_url:
            base_url = _sanitize_start_url(meta.get("base_url")) or None
    except HTTPException:
        pass  # name/base_url fallback is sufficient for playback

    task_text = build_task_text(automation_name, base_url)

    # 2) Remote worker dispatch path
    if target_machine_id != "cloud_run":
        run_id = process_manager.reserve_run_id()
        if not worker_hub.reserve_worker_for_run(target_machine_id, run_id):
            worker = worker_hub.get_worker(target_machine_id)
            state_label = worker.status if worker else "offline"
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Target machine '{target_machine_id}' is {state_label} and cannot accept a job.",
            )

        execution_id: Optional[int] = None
        try:
            exec_resp = requests.post(
                f"{API_URL}/execute",
                json={"automation_id": request.automation_id},
                headers={"X-API-Key": api_key},
                timeout=15,
            )
            if exec_resp.status_code == 201:
                execution_id = exec_resp.json().get("id")
        except requests.RequestException as exc:
            _buffer_log(logs, "WARN", f"Execution record request failed: {exc}")

        remote_run = process_manager.register_remote_run(
            run_id=run_id,
            automation_id=request.automation_id,
            execution_id=execution_id,
            machine_id=target_machine_id,
        )
        _remote_run_api_keys[run_id] = api_key
        remote_run.append_log(f"Dispatching guided playback to remote worker '{target_machine_id}'...")

        job_payload = {
            "type": "start_run",
            "run_id": run_id,
            "mode": "guided",
            "automation_id": request.automation_id,
            "execution_id": execution_id,
            "task_text": task_text,
            "steps": steps,
            "start_url": base_url,
            "save_as_skill": None,
            "max_steps": DEFAULT_REMOTE_MAX_STEPS,
        }
        sent = await worker_hub.send_to_worker(target_machine_id, job_payload)
        if not sent:
            worker_hub.release_worker_from_run(target_machine_id, run_id)
            _remote_run_api_keys.pop(run_id, None)
            process_manager.complete_remote_run(
                run_id,
                status="failed",
                returncode=1,
                api_url=API_URL,
                api_key=api_key,
                error_message=f"Failed to transmit job to worker '{target_machine_id}'.",
            )
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Target machine '{target_machine_id}' disconnected during dispatch.",
            )

        _flush_orchestration_logs(logs, execution_id, api_key)
        return RunResponse(
            execution_id=execution_id,
            run_id=run_id,
            automation_id=request.automation_id,
            step_count=len(steps),
            status="started",
            message=f"Playback dispatched to '{target_machine_id}' for '{automation_name}' ({len(steps)} steps).",
            machine_id=target_machine_id,
        )

    # 3) Write the files the local playback client reads (and mirror to GCS when enabled)
    try:
        (CLIENT_DIR / "recorded_steps.json").write_text(
            json.dumps(steps, indent=2), encoding="utf-8"
        )
        (CLIENT_DIR / "generated_task.txt").write_text(
            task_text, encoding="utf-8"
        )
    except OSError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to write playback files in {CLIENT_DIR}: {exc}",
        )

    try:
        adapter = _get_dashboard_storage()
        if adapter.backend == "gcs":
            adapter.save_json("recorded_steps.json", steps)
            adapter.save_bytes(
                "generated_task.txt",
                task_text.encode("utf-8"),
                content_type="text/plain; charset=utf-8",
            )
    except Exception as exc:
        _buffer_log(logs, "WARN", f"GCS playback artifact mirror skipped: {exc}")
    _buffer_log(logs, "INFO", "Playback files written",
                {"client_dir": str(CLIENT_DIR), "base_url": base_url})

    # 4) Create the execution record (best effort — playback can run without it)
    execution_id = None
    try:
        exec_resp = requests.post(
            f"{API_URL}/execute",
            json={"automation_id": request.automation_id},
            headers={"X-API-Key": api_key},
            timeout=15,
        )
        if exec_resp.status_code == 201:
            execution_id = exec_resp.json().get("id")
            _buffer_log(logs, "INFO", "Execution record created",
                        {"execution_id": execution_id})
        else:
            _buffer_log(logs, "WARN", "Could not create execution record",
                        {"status_code": exec_resp.status_code})
    except requests.RequestException as exc:
        _buffer_log(logs, "WARN", f"Execution record request failed: {exc}")

    # 5) Spawn the playback subprocess (watcher finalizes status on exit)
    env = os.environ.copy()
    env.update(_resolve_recording_env(api_key))
    if execution_id is not None:
        env["WEBAI_EXECUTION_ID"] = str(execution_id)
        env["WEBAI_API_URL"] = API_URL
        env["WEBAI_API_KEY"] = api_key

    run = process_manager.spawn(
        automation_id=request.automation_id,
        execution_id=execution_id,
        python_exe=_select_playback_python(),
        script=PLAYBACK_SCRIPT,
        cwd=CLIENT_DIR,
        env=env,
        api_url=API_URL,
        api_key=api_key,
    )
    _buffer_log(logs, "INFO", f"Playback subprocess spawned (run_id={run.run_id})",
                {"run_id": run.run_id, "pid": run.process.pid})
    _flush_orchestration_logs(logs, execution_id, api_key)

    return RunResponse(
        execution_id=execution_id,
        run_id=run.run_id,
        automation_id=request.automation_id,
        step_count=len(steps),
        status="started",
        message=f"Playback started for '{automation_name}' ({len(steps)} steps).",
        machine_id="cloud_run",
    )


@app.post("/api/automations/autonomous")
async def run_autonomous_task_endpoint(
    payload: AutonomousTaskRequest,
    http_request: Request,
    x_api_key: Optional[str] = Header(default=None),
    _role: str = Depends(require_role(["DEVELOPER", "ADMIN"])),
) -> Dict[str, Any]:
    """
    Execute an autonomous plain-English AI task on Cloud Run or a remote worker.

    Sanitizes ``start_url``, enforces the ``max_steps=25`` cost guardrail, and
    dispatches either locally via ``run_autonomous.py`` or remotely over ``/ws/worker``.
    """
    _rate_limiter.check("dispatch", _client_ip_from_request(http_request), limit=60)
    api_key = _require_api_key(x_api_key)
    clean_task = (payload.task or "").strip()
    if not clean_task:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Task prompt cannot be empty.",
        )

    clean_url = _sanitize_start_url(payload.start_url)
    if clean_url and not re.search(r"^\s*open\s+", clean_task, re.IGNORECASE | re.MULTILINE):
        task_text = f"Open {clean_url}\n{clean_task}\n"
    else:
        task_text = f"{clean_task}\n"

    target_machine_id = (payload.target_machine_id or "cloud_run").strip() or "cloud_run"
    clean_skill = payload.save_as_skill.strip() if payload.save_as_skill and payload.save_as_skill.strip() else None

    if target_machine_id != "cloud_run":
        run_id = process_manager.reserve_run_id()
        if not worker_hub.reserve_worker_for_run(target_machine_id, run_id):
            worker = worker_hub.get_worker(target_machine_id)
            state_label = worker.status if worker else "offline"
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Target machine '{target_machine_id}' is {state_label} and cannot accept a job.",
            )

        execution_id: Optional[int] = None
        try:
            exec_resp = requests.post(
                f"{API_URL}/execute",
                json={"automation_id": 0},
                headers={"X-API-Key": api_key},
                timeout=10,
            )
            if exec_resp.status_code == 201:
                execution_id = exec_resp.json().get("id")
        except requests.RequestException:
            pass

        summary_hint = clean_skill or (clean_task.splitlines()[0].strip()[:90] if clean_task else "Autonomous AI Task")
        remote_run = process_manager.register_remote_run(
            run_id=run_id,
            automation_id=0,
            execution_id=execution_id,
            machine_id=target_machine_id,
            task_summary=summary_hint,
        )
        _remote_run_api_keys[run_id] = api_key
        remote_run.append_log(f"Dispatching autonomous task to remote worker '{target_machine_id}'...")

        job_payload = {
            "type": "start_run",
            "run_id": run_id,
            "mode": "autonomous",
            "automation_id": 0,
            "execution_id": execution_id,
            "task_text": task_text,
            "steps": [],
            "start_url": clean_url or None,
            "save_as_skill": clean_skill,
            "max_steps": DEFAULT_REMOTE_MAX_STEPS,
        }
        sent = await worker_hub.send_to_worker(target_machine_id, job_payload)
        if not sent:
            worker_hub.release_worker_from_run(target_machine_id, run_id)
            _remote_run_api_keys.pop(run_id, None)
            process_manager.complete_remote_run(
                run_id,
                status="failed",
                returncode=1,
                api_url=API_URL,
                api_key=api_key,
                error_message=f"Failed to transmit autonomous job to worker '{target_machine_id}'.",
            )
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Target machine '{target_machine_id}' disconnected during dispatch.",
            )

        return {
            "status": "started",
            "run_id": run_id,
            "execution_id": execution_id,
            "machine_id": target_machine_id,
            "message": f"Autonomous AI execution dispatched to '{target_machine_id}'.",
        }

    try:
        CLIENT_DIR.mkdir(parents=True, exist_ok=True)
        (CLIENT_DIR / "generated_task.txt").write_text(task_text, encoding="utf-8")
    except OSError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to write generated_task.txt in {CLIENT_DIR}: {exc}",
        )

    logs: List[Dict[str, Any]] = []
    _buffer_log(logs, "INFO", "Dashboard: starting autonomous AI task", {"start_url": clean_url or None})

    try:
        adapter = _get_dashboard_storage()
        if adapter.backend == "gcs":
            adapter.save_bytes(
                "generated_task.txt",
                task_text.encode("utf-8"),
                content_type="text/plain; charset=utf-8",
            )
    except Exception as exc:
        _buffer_log(logs, "WARN", f"GCS autonomous task mirror skipped: {exc}")

    # Best-effort execution record creation (automation_id=0 may return 404 if FK enforced)
    execution_id = None
    try:
        exec_resp = requests.post(
            f"{API_URL}/execute",
            json={"automation_id": 0},
            headers={"X-API-Key": api_key},
            timeout=10,
        )
        if exec_resp.status_code == 201:
            execution_id = exec_resp.json().get("id")
    except requests.RequestException as exc:
        _buffer_log(logs, "WARN", f"Autonomous execution record skipped: {exc}")

    env = os.environ.copy()
    env.update(_resolve_recording_env(api_key))
    env["TOKEN"] = os.getenv("TOKEN", "cloud-session-token")
    env["WEBAI_API_URL"] = API_URL
    env["WEBAI_API_KEY"] = api_key
    if execution_id is not None:
        env["WEBAI_EXECUTION_ID"] = str(execution_id)
    if clean_skill:
        env["WEBAI_SAVE_SKILL_NAME"] = clean_skill

    run = process_manager.spawn(
        automation_id=0,
        execution_id=execution_id,
        python_exe=_select_playback_python(),
        script="run_autonomous.py",
        cwd=CLIENT_DIR,
        env=env,
        api_url=API_URL,
        api_key=api_key,
    )
    _buffer_log(logs, "INFO", f"Autonomous subprocess spawned (run_id={run.run_id})", {"run_id": run.run_id})
    _flush_orchestration_logs(logs, execution_id, api_key)

    return {
        "status": "started",
        "run_id": run.run_id,
        "execution_id": execution_id,
        "machine_id": "cloud_run",
        "message": "Autonomous AI execution started.",
    }


@app.post("/api/automations/record", status_code=status.HTTP_202_ACCEPTED)
async def record_automation_endpoint(
    req: RecordRequest,
    x_api_key: Optional[str] = Header(default=None),
    _role: str = Depends(require_role(["DEVELOPER", "ADMIN"])),
) -> Dict[str, Any]:
    """
    Launch an interactive browser session to record a new automation.

    Spawns ``record_then_run.py`` in non-headless Chromium mode. Intercepts
    user clicks, inputs, and data extractions, and automatically uploads the
    result to the API database on completion.

    Args:
        req: RecordRequest containing name, start_url, and optional description.
        x_api_key: Caller's X-API-Key header.

    Returns:
        Dict with status, run_id, and confirmation message.
    """
    api_key = _require_api_key(x_api_key)
    logs: List[Dict[str, Any]] = []
    _buffer_log(logs, "INFO", f"Dashboard: starting recording session for '{req.name}'",
                {"name": req.name, "start_url": req.start_url})

    if not _probe_http(f"{API_URL}/health"):
        _buffer_log(logs, "ERROR", "API server unreachable prior to recording launch")
        _flush_orchestration_logs(logs, None, api_key)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"API server unreachable at {API_URL}",
        )

    python_exe = _select_playback_python()
    cwd = CLIENT_DIR
    env = os.environ.copy()
    env["WEBAI_START_URL"] = req.start_url
    env["WEBAI_AUTOMATION_NAME"] = req.name
    env["WEBAI_AUTOMATION_DESC"] = req.description or ""
    env["WEBAI_AUTO_IMPORT"] = "1"
    env["WEBAI_API_URL"] = API_URL
    env["WEBAI_API_KEY"] = api_key

    run = process_manager.spawn(
        automation_id=0,
        execution_id=None,
        python_exe=python_exe,
        script="record_then_run.py",
        cwd=cwd,
        env=env,
        api_url=API_URL,
        api_key=api_key,
    )
    _buffer_log(logs, "INFO", f"Recording process spawned (run_id={run.run_id})")
    _flush_orchestration_logs(logs, None, api_key)

    return {
        "status": "recording_started",
        "run_id": run.run_id,
        "message": f"Interactive recording started for '{req.name}'. Perform your actions in the opened Chromium browser window.",
    }


@app.delete("/api/automations/{automation_id}", status_code=status.HTTP_200_OK)
async def delete_automation(
    automation_id: int,
    x_api_key: Optional[str] = Header(default=None),
    _role: str = Depends(require_role(["ADMIN"])),
) -> Dict[str, Any]:
    """
    Delete an automation and its dependent records via the API server.

    Proxies ``DELETE /automations/{id}`` to the API server, which cascades the
    deletion to ``automation_configs``, ``execution_history``,
    ``execution_logs`` and ``scheduled_runs``. A best-effort audit log entry
    is appended so the deletion is traceable.

    Args:
        automation_id: Database ID of the automation to delete.
        x_api_key: Caller's X-API-Key header.

    Returns:
        A summary dict with ``success``, ``automation_id`` and ``message``.
    """
    api_key = _require_api_key(x_api_key)
    logs: List[Dict[str, Any]] = []
    _buffer_log(logs, "INFO", f"Dashboard: deleting automation {automation_id}",
                {"automation_id": automation_id})

    try:
        resp = requests.delete(
            f"{API_URL}/automations/{automation_id}",
            headers={"X-API-Key": api_key},
            timeout=15,
        )
    except requests.RequestException as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"API server unreachable at {API_URL}: {exc}",
        )

    if resp.status_code not in (200, 204):
        raise HTTPException(status_code=resp.status_code, detail=_safe_detail(resp))

    _buffer_log(logs, "INFO", f"Automation {automation_id} deleted successfully",
                {"automation_id": automation_id})
    # Best-effort audit log — no execution_id to attach to, so skip batch upload
    # (the API server has no standalone audit endpoint; deletion is logged here only)
    return {
        "success": True,
        "automation_id": automation_id,
        "message": f"Automation {automation_id} deleted successfully.",
    }


@app.post("/api/automations/import", status_code=status.HTTP_201_CREATED)
async def import_automation(file: UploadFile = File(...),
                            name: str = Form(...),
                            description: str = Form(""),
                            x_api_key: Optional[str] = Header(default=None),
                            _role: str = Depends(require_role(["DEVELOPER", "ADMIN"]))) -> Dict[str, Any]:
    """
    Import a recorded_steps.json file as a new database automation.

    Replaces the interactive `import_to_database.py` flow. The recording is
    uploaded directly from the browser; the starting URL is derived from the
    first recorded step and stored as the automation's `base_url`.

    Args:
        file: Uploaded `recorded_steps.json` file.
        name: Automation name (form field).
        description: Optional description (form field).
        x_api_key: Caller's X-API-Key header.

    Returns:
        Import summary including the new `automation_id`.
    """
    api_key = _require_api_key(x_api_key)

    raw = await file.read()
    try:
        steps_raw = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Uploaded file is not valid JSON: {exc}",
        )

    steps = validate_steps_payload(steps_raw)
    base_url = derive_base_url(steps)

    try:
        resp = requests.post(
            f"{API_URL}/automations",
            json={
                "name": name,
                "description": description or "Imported via WebAI Dashboard",
                "base_url": base_url,
                "steps_json": steps,
                "is_template": False,
            },
            headers={"X-API-Key": api_key},
            timeout=30,
        )
    except requests.RequestException as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"API server unreachable at {API_URL}: {exc}",
        )
    if resp.status_code not in (200, 201):
        raise HTTPException(status_code=resp.status_code, detail=_safe_detail(resp))

    created = resp.json()
    return {
        "success": True,
        "automation_id": created.get("id"),
        "name": name,
        "step_count": len(steps),
        "base_url": base_url,
    }


# ---------------------------------------------------------------------------
# Execution monitoring endpoints
# ---------------------------------------------------------------------------

@app.get("/api/executions")
async def list_executions(limit: int = 20,
                          x_api_key: Optional[str] = Header(default=None)) -> Any:
    """
    List recent executions, annotated with live subprocess status.

    When an execution was launched by this dashboard and its playback process
    is still alive (or just finished), a `live_status` field is merged into
    the response so the front-end can show real-time progress.
    """
    api_key = _require_api_key(x_api_key)
    executions = _proxy_get("/executions", api_key, params={"limit": limit})
    for execution in executions:
        run = process_manager.get_by_execution(execution.get("id"))
        execution["live_status"] = run.status if run else None
    return executions


@app.get("/api/executions/{execution_id}/logs")
async def get_execution_logs(execution_id: int, limit: int = 200,
                             x_api_key: Optional[str] = Header(default=None)) -> Any:
    """Fetch logs for one execution (logs viewer modal data source)."""
    api_key = _require_api_key(x_api_key)
    return _proxy_get(f"/executions/{execution_id}/logs", api_key, params={"limit": limit})


_OUTPUT_JSON_PATTERN = re.compile(r"(?:^|/)run_(\d+)_output\.json$")


def _extract_run_summary(output_data: Any) -> str:
    """Derive a concise human-readable task summary from run output metadata."""
    if not isinstance(output_data, dict):
        return "Autonomous AI Task"
    res = output_data.get("result")
    raw = output_data.get("task_summary") or ""
    if not raw and isinstance(res, dict):
        raw = res.get("summary") or res.get("value") or res.get("error") or ""
    cleaned = re.sub(r"\s+", " ", str(raw or "")).strip()
    if not cleaned:
        return "Autonomous AI Task"
    return cleaned if len(cleaned) <= 90 else (cleaned[:87] + "...")


def _hydrate_persisted_runs(existing_ids: set, limit: int = 30) -> List[Dict[str, Any]]:
    """Load persisted run metadata from local recordings/ and GCS for restart resilience."""
    discovered: Dict[int, str] = {}

    rec_dir = CLIENT_DIR / "recordings"
    if rec_dir.exists():
        for p in rec_dir.iterdir():
            if p.is_file():
                m = _OUTPUT_JSON_PATTERN.match(p.name)
                if m:
                    discovered[int(m.group(1))] = f"recordings/{p.name}"

    try:
        adapter = _get_dashboard_storage()
        if adapter.backend == "gcs":
            for rel in adapter.list_files("recordings/") or []:
                m = _OUTPUT_JSON_PATTERN.search(str(rel))
                if m:
                    discovered.setdefault(int(m.group(1)), str(rel))
    except Exception:
        pass

    hydrated: List[Dict[str, Any]] = []
    for rid in sorted(discovered.keys(), reverse=True):
        if rid in existing_ids:
            continue
        if len(hydrated) >= limit:
            break
        raw = _load_run_artifact_bytes(rid, discovered[rid])
        if raw is None:
            continue
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception:
            continue
        res = data.get("result") if isinstance(data, dict) else None
        ok = bool(isinstance(res, dict) and res.get("success"))
        summary = _extract_run_summary(data)
        saved_at = data.get("saved_at") if isinstance(data, dict) else None
        elapsed_val = data.get("elapsed_sec") if isinstance(data, dict) else None
        logs_list = data.get("logs") if isinstance(data, dict) and isinstance(data.get("logs"), list) else None
        if elapsed_val is None or logs_list is None:
            raw_logs = _load_run_artifact_bytes(rid, f"recordings/run_{rid}_logs.json")
            if raw_logs is not None:
                try:
                    logs_obj = json.loads(raw_logs.decode("utf-8"))
                    if isinstance(logs_obj, dict):
                        if elapsed_val is None:
                            elapsed_val = logs_obj.get("elapsed_sec")
                        if logs_list is None and isinstance(logs_obj.get("logs"), list):
                            logs_list = logs_obj.get("logs")
                except Exception:
                    pass
        hydrated.append({
            "run_id": rid,
            "automation_id": data.get("automation_id", 0) if isinstance(data, dict) else 0,
            "execution_id": data.get("execution_id") if isinstance(data, dict) else None,
            "status": "success" if ok else "failed",
            "started_at": saved_at,
            "finished_at": saved_at,
            "returncode": 0 if ok else 1,
            "elapsed_sec": elapsed_val,
            "logs_count": len(logs_list) if logs_list is not None else 0,
            "stop_requested": False,
            "task_summary": summary,
            "automation_name": summary,
            "hydrated": True,
        })
    return hydrated


@app.get("/api/runs")
async def list_runs() -> List[Dict[str, Any]]:
    """List live + persisted runs (merged local/GCS), sorted descending by run_id."""
    merged: Dict[int, Dict[str, Any]] = {}
    for run in process_manager.list_runs():
        entry = run.to_dict()
        if not entry.get("task_summary"):
            local_out = CLIENT_DIR / "recordings" / f"run_{run.run_id}_output.json"
            if run.status != "running" and local_out.exists():
                try:
                    out_obj = json.loads(local_out.read_text(encoding="utf-8"))
                    if isinstance(out_obj, dict):
                        entry["task_summary"] = _extract_run_summary(out_obj)
                except Exception:
                    pass
            if not entry.get("task_summary"):
                entry["task_summary"] = "Autonomous AI Task" if run.automation_id == 0 else f"Automation #{run.automation_id}"
        entry.setdefault("automation_name", entry["task_summary"])
        merged[int(run.run_id)] = entry

    for h in _hydrate_persisted_runs(set(merged.keys())):
        merged.setdefault(int(h["run_id"]), h)

    return sorted(merged.values(), key=lambda r: int(r["run_id"]), reverse=True)


def _load_run_artifact_bytes(run_id: int, rel_path: str, local_only: bool = False) -> Optional[bytes]:
    """Load recording or output artifact from local disk with optional GCS fallback."""
    local_file = CLIENT_DIR / Path(rel_path)
    if local_file.exists():
        return local_file.read_bytes()
    if local_only:
        return None
    try:
        adapter = _get_dashboard_storage()
        if adapter.backend == "gcs":
            return adapter.load_bytes(rel_path)
    except Exception:
        pass
    return None


EXPORT_EXTENSION_MIME_TYPES: Dict[str, str] = {
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".csv": "text/csv; charset=utf-8",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain; charset=utf-8",
}


def _resolve_export_meta(run_id: int, output_data: Any, local_only: bool = False) -> Optional[Dict[str, Any]]:
    """Locate verified export artifact metadata from run output JSON or probe existing exports."""
    if isinstance(output_data, dict):
        exp = output_data.get("export_file")
        if isinstance(exp, dict) and exp.get("rel_path"):
            exp_rel = str(exp["rel_path"])
            if (CLIENT_DIR / Path(exp_rel)).exists() or _load_run_artifact_bytes(run_id, exp_rel, local_only=local_only) is not None:
                return exp

    for ext, ctype in EXPORT_EXTENSION_MIME_TYPES.items():
        rel_path = f"recordings/run_{run_id}_export{ext}"
        if (CLIENT_DIR / Path(rel_path)).exists() or _load_run_artifact_bytes(run_id, rel_path, local_only=local_only) is not None:
            return {
                "filename": f"run_{run_id}_export{ext}",
                "rel_path": rel_path,
                "content_type": ctype,
            }
    return None


@app.get("/api/runs/{run_id}/live")
async def get_run_live(run_id: int, x_api_key: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    """Return live elapsed status, timestamped logs, media availability, export metadata, and extracted output."""
    _require_api_key(x_api_key)
    run = process_manager.get_run(run_id)
    is_running = run is not None and run.status == "running"

    has_video = (CLIENT_DIR / "recordings" / f"run_{run_id}.webm").exists()
    has_image = (CLIENT_DIR / "recordings" / f"run_{run_id}.png").exists()
    media_type: Optional[str] = "video" if has_video else ("image" if has_image else None)

    output_data: Any = None
    raw_output = _load_run_artifact_bytes(run_id, f"recordings/run_{run_id}_output.json", local_only=is_running)
    if raw_output is not None:
        try:
            output_data = json.loads(raw_output.decode("utf-8"))
        except Exception:
            output_data = None

    if media_type is None:
        if _load_run_artifact_bytes(run_id, f"recordings/run_{run_id}.webm", local_only=is_running) is not None:
            media_type = "video"
        elif _load_run_artifact_bytes(run_id, f"recordings/run_{run_id}.png", local_only=is_running) is not None:
            media_type = "image"

    export_file = _resolve_export_meta(run_id, output_data, local_only=is_running)

    persisted_logs_data: Any = None
    if run is None or not run.logs:
        raw_logs = _load_run_artifact_bytes(run_id, f"recordings/run_{run_id}_logs.json", local_only=is_running)
        if raw_logs is not None:
            try:
                persisted_logs_data = json.loads(raw_logs.decode("utf-8"))
            except Exception:
                persisted_logs_data = None

    if run is None and media_type is None and output_data is None and export_file is None and persisted_logs_data is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Run {run_id} not found")

    if run is not None:
        resolved_status = run.status
        resolved_elapsed = run.elapsed_sec
        resolved_logs = list(run.logs)
        if not resolved_logs and isinstance(persisted_logs_data, dict):
            resolved_logs = persisted_logs_data.get("logs") or []
    else:
        logs_src = persisted_logs_data if isinstance(persisted_logs_data, dict) else (output_data if isinstance(output_data, dict) else {})
        resolved_logs = logs_src.get("logs") or (output_data.get("logs") if isinstance(output_data, dict) else []) or []
        resolved_elapsed = logs_src.get("elapsed_sec")
        if resolved_elapsed is None and isinstance(output_data, dict):
            resolved_elapsed = output_data.get("elapsed_sec")
        if resolved_elapsed is None:
            resolved_elapsed = 0.0
        out_res = output_data.get("result") if isinstance(output_data, dict) else None
        if isinstance(logs_src.get("status"), str):
            resolved_status = logs_src["status"]
        elif isinstance(out_res, dict) and "success" in out_res:
            resolved_status = "success" if out_res.get("success") else "failed"
        else:
            resolved_status = "completed"

    resolved_automation_id = run.automation_id if run else (output_data.get("automation_id") if isinstance(output_data, dict) else None)
    resolved_execution_id = run.execution_id if run else (output_data.get("execution_id") if isinstance(output_data, dict) else None)

    return {
        "run_id": run_id,
        "automation_id": resolved_automation_id,
        "execution_id": resolved_execution_id,
        "machine_id": getattr(run, "machine_id", "cloud_run") if run else "cloud_run",
        "status": resolved_status,
        "elapsed_sec": resolved_elapsed,
        "logs": resolved_logs,
        "has_media": media_type is not None,
        "media_type": media_type,
        "output_data": output_data,
        "export_file": export_file,
    }


@app.get("/api/runs/{run_id}/export")
async def download_run_export(run_id: int, x_api_key: Optional[str] = Header(default=None)) -> Response:
    """Download an exported run artifact (`.xlsx`, `.csv`, `.docx`, `.txt`) from local disk or GCS."""
    _require_api_key(x_api_key)

    output_data: Any = None
    raw_output = _load_run_artifact_bytes(run_id, f"recordings/run_{run_id}_output.json")
    if raw_output is not None:
        try:
            output_data = json.loads(raw_output.decode("utf-8"))
        except Exception:
            output_data = None

    export_meta = _resolve_export_meta(run_id, output_data)
    if not export_meta:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"No exported artifact found for run {run_id}")

    rel_path = str(export_meta.get("rel_path"))
    data = _load_run_artifact_bytes(run_id, rel_path)
    if data is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Exported artifact bytes unavailable for run {run_id}")

    raw_name = str(export_meta.get("filename") or Path(rel_path).name)
    safe_name = os.path.basename(raw_name).replace('"', "")
    ext = Path(safe_name).suffix.lower() or Path(rel_path).suffix.lower()
    content_type = str(export_meta.get("content_type") or EXPORT_EXTENSION_MIME_TYPES.get(ext, "application/octet-stream"))

    return Response(
        content=data,
        status_code=status.HTTP_200_OK,
        media_type=content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{safe_name}"',
            "Content-Length": str(len(data)),
        },
    )


@app.post("/api/runs/{run_id}/stop")
async def stop_run_endpoint(
    run_id: int,
    x_api_key: Optional[str] = Header(default=None),
    _role: str = Depends(require_role(["DEVELOPER", "ADMIN"])),
) -> Dict[str, Any]:
    """Terminate an active local subprocess or forward stop_run to a remote worker."""
    _require_api_key(x_api_key)
    run = process_manager.stop_run(run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Run {run_id} not found")
    if isinstance(run, RemotePlaybackRun):
        await worker_hub.send_to_worker(run.machine_id, {"type": "stop_run", "run_id": run_id})
    return run.to_dict()


@app.post("/api/runs/{run_id}/artifacts")
async def upload_run_artifacts(
    run_id: int,
    http_request: Request,
    x_worker_key: Optional[str] = Header(default=None),
    x_api_key: Optional[str] = Header(default=None),
    recording_webm: Optional[UploadFile] = File(default=None),
    failure_png: Optional[UploadFile] = File(default=None),
    output_json: Optional[UploadFile] = File(default=None),
    logs_json: Optional[UploadFile] = File(default=None),
    export_file: Optional[UploadFile] = File(default=None),
) -> Dict[str, Any]:
    """
    Accept multipart run artifacts from authenticated remote workers.

    Persists artifacts locally under ``CLIENT_DIR/recordings`` and mirrors them
    to GCS via ``_get_dashboard_storage()`` so remote workers need no GCP credentials.
    """
    _rate_limiter.check("artifacts", _client_ip_from_request(http_request), limit=120)
    supplied_key = x_worker_key or x_api_key
    if not worker_hub.authenticate(supplied_key):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid worker API key.")

    rec_dir = CLIENT_DIR / "recordings"
    rec_dir.mkdir(parents=True, exist_ok=True)
    adapter = _get_dashboard_storage()
    saved: List[str] = []

    async def _persist_bytes(raw: bytes, rel_path: str, content_type: str, is_json: bool = False) -> None:
        dest = CLIENT_DIR / Path(rel_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(raw)
        if getattr(adapter, "backend", "local") == "gcs":
            if is_json:
                try:
                    adapter.save_json(rel_path, json.loads(raw.decode("utf-8")))
                except Exception:
                    adapter.save_bytes(rel_path, raw, content_type=content_type)
            else:
                adapter.save_bytes(rel_path, raw, content_type=content_type)
        saved.append(rel_path)

    async def _persist_upload(upload: Optional[UploadFile], rel_path: str, content_type: str, is_json: bool = False) -> Optional[bytes]:
        if upload is None:
            return None
        raw = await upload.read()
        await _persist_bytes(raw, rel_path, content_type, is_json=is_json)
        return raw

    await _persist_upload(recording_webm, f"recordings/run_{run_id}.webm", "video/webm")
    await _persist_upload(failure_png, f"recordings/run_{run_id}.png", "image/png")

    raw_output_bytes: Optional[bytes] = None
    if output_json is not None:
        raw_output_bytes = await output_json.read()

    await _persist_upload(logs_json, f"recordings/run_{run_id}_logs.json", "application/json", is_json=True)

    uploaded_export_meta: Optional[Dict[str, Any]] = None
    if export_file is not None:
        orig_name = os.path.basename((export_file.filename or "").replace("\\", "/")).strip()
        ext = Path(orig_name).suffix.lower() or ".txt"
        if ext not in EXPORT_EXTENSION_MIME_TYPES:
            ext = ".txt"
        ctype = EXPORT_EXTENSION_MIME_TYPES.get(ext, "application/octet-stream")
        export_rel = f"recordings/run_{run_id}_export{ext}"
        raw_export = await _persist_upload(export_file, export_rel, ctype)
        if raw_export is not None:
            for other_ext in EXPORT_EXTENSION_MIME_TYPES:
                if other_ext != ext:
                    stale_file = CLIENT_DIR / "recordings" / f"run_{run_id}_export{other_ext}"
                    if stale_file.exists() and stale_file.is_file():
                        try:
                            stale_file.unlink()
                        except OSError:
                            pass
            uploaded_export_meta = {
                "filename": orig_name or f"run_{run_id}_export{ext}",
                "rel_path": export_rel,
                "content_type": ctype,
                "size_bytes": len(raw_export),
            }

    rel_output = f"recordings/run_{run_id}_output.json"
    if raw_output_bytes is not None:
        try:
            out_obj = json.loads(raw_output_bytes.decode("utf-8"))
        except Exception:
            out_obj = None
        if isinstance(out_obj, dict) and uploaded_export_meta is not None:
            out_obj["export_file"] = uploaded_export_meta
            raw_output_bytes = json.dumps(out_obj, indent=2, default=str, ensure_ascii=False).encode("utf-8")
        await _persist_bytes(raw_output_bytes, rel_output, "application/json", is_json=True)
    elif uploaded_export_meta is not None:
        existing_bytes = _load_run_artifact_bytes(run_id, rel_output)
        if existing_bytes is not None:
            try:
                existing_obj = json.loads(existing_bytes.decode("utf-8"))
                if isinstance(existing_obj, dict):
                    existing_obj["export_file"] = uploaded_export_meta
                    reconciled_bytes = json.dumps(existing_obj, indent=2, default=str, ensure_ascii=False).encode("utf-8")
                    await _persist_bytes(reconciled_bytes, rel_output, "application/json", is_json=True)
            except Exception:
                pass

    return {"status": "ok", "run_id": run_id, "saved": saved}


@app.get("/api/runs/{run_id}/media")
async def get_run_media(
    run_id: int,
    range_header: Optional[str] = Header(default=None, alias="Range"),
    x_api_key: Optional[str] = Header(default=None),
) -> Response:
    """Serve run video (`video/webm`) or failure screenshot (`image/png`) with Range support."""
    # Allow query/header API key or browser <video> tag requests cleanly when header present
    if x_api_key is not None:
        _require_api_key(x_api_key)

    data = _load_run_artifact_bytes(run_id, f"recordings/run_{run_id}.webm")
    content_type = "video/webm"
    if data is None:
        data = _load_run_artifact_bytes(run_id, f"recordings/run_{run_id}.png")
        content_type = "image/png"

    if data is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"No recorded media for run {run_id}")

    total = len(data)
    if range_header and range_header.startswith("bytes="):
        spec = range_header[6:].split(",")[0].strip()
        start_str, _, end_str = spec.partition("-")
        try:
            start = int(start_str) if start_str else 0
            end = int(end_str) if end_str else total - 1
        except ValueError:
            raise HTTPException(status_code=status.HTTP_416_REQUESTED_RANGE_NOT_SATISFIABLE, detail="Invalid Range")
        end = min(end, total - 1)
        if start < 0 or start > end or start >= total:
            raise HTTPException(status_code=status.HTTP_416_REQUESTED_RANGE_NOT_SATISFIABLE, detail="Range out of bounds")
        chunk = data[start : end + 1]
        return Response(
            content=chunk,
            status_code=status.HTTP_206_PARTIAL_CONTENT,
            media_type=content_type,
            headers={
                "Content-Range": f"bytes {start}-{end}/{total}",
                "Accept-Ranges": "bytes",
                "Content-Length": str(len(chunk)),
            },
        )

    return Response(
        content=data,
        status_code=status.HTTP_200_OK,
        media_type=content_type,
        headers={
            "Accept-Ranges": "bytes",
            "Content-Length": str(total),
        },
    )


@app.get("/api/runs/{run_id}/stream.mjpg")
async def stream_run_mjpeg(
    run_id: int,
    x_api_key: Optional[str] = Header(default=None),
) -> StreamingResponse:
    """Stream live CDP screencast JPEG frames from local disk or remote worker buffer."""
    if x_api_key is not None:
        _require_api_key(x_api_key)

    run = process_manager.get_run(run_id)
    live_jpg = CLIENT_DIR / "recordings" / f"run_{run_id}_live.jpg"
    latest_remote = worker_hub.get_latest_frame(run_id)
    if run is None and not live_jpg.exists() and latest_remote is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Live stream not found for run {run_id}")

    is_remote = isinstance(run, RemotePlaybackRun) or worker_hub.get_worker_for_run(run_id) is not None

    async def frame_generator():
        last_bytes: Optional[bytes] = None
        viewer_registered = False
        try:
            if is_remote:
                await worker_hub.add_stream_viewer(run_id)
                viewer_registered = True

            while True:
                data: Optional[bytes] = None
                if is_remote:
                    data = worker_hub.get_latest_frame(run_id)
                if data is None and live_jpg.exists():
                    try:
                        data = live_jpg.read_bytes()
                    except OSError:
                        data = None

                if data and data != last_bytes:
                    last_bytes = data
                    header = (
                        b"--frame\r\n"
                        b"Content-Type: image/jpeg\r\n"
                        + f"Content-Length: {len(data)}\r\n\r\n".encode("ascii")
                    )
                    yield header + data + b"\r\n"

                if run is None or run.status != "running":
                    break
                await asyncio.sleep(0.1)
        finally:
            if viewer_registered:
                await worker_hub.remove_stream_viewer(run_id)

    return StreamingResponse(
        frame_generator(),
        media_type="multipart/x-mixed-replace; boundary=frame",
        headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
    )


# ---------------------------------------------------------------------------
# Distributed Worker Control Plane endpoints & WebSocket bridges
# ---------------------------------------------------------------------------

@app.get("/api/machines")
async def list_machines() -> List[Dict[str, Any]]:
    """Return Cloud Run built-in runner plus all registered remote worker machines."""
    return worker_hub.list_machines()


def _extract_worker_ws_key(websocket: WebSocket) -> Optional[str]:
    """Read worker authentication token from headers or query parameters."""
    hdr_key = websocket.headers.get("x-worker-key")
    if hdr_key:
        return hdr_key
    auth = websocket.headers.get("authorization") or ""
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return websocket.query_params.get("api_key") or websocket.query_params.get("key")


@app.websocket("/ws/worker")
async def worker_websocket(websocket: WebSocket) -> None:
    """
    Persistent bidirectional WebSocket for remote worker registration, heartbeats,
    job dispatch, on-demand CDP frames, live logs, and run completion events.
    """
    supplied_key = _extract_worker_ws_key(websocket)
    if supplied_key is not None and not worker_hub.authenticate(supplied_key):
        await websocket.close(code=1008)
        return

    await websocket.accept()
    machine_id: Optional[str] = None
    loop = asyncio.get_running_loop()

    try:
        while True:
            raw_msg = await websocket.receive_json()
            if not isinstance(raw_msg, dict):
                continue
            msg_type = raw_msg.get("type")

            if msg_type == "register":
                reg_key = supplied_key or raw_msg.get("api_key")
                if not worker_hub.authenticate(reg_key):
                    await websocket.close(code=1008)
                    return
                machine_id = str(raw_msg.get("machine_id") or "").strip()
                if not machine_id:
                    await websocket.close(code=1008)
                    return
                worker_hub.register_worker(
                    machine_id=machine_id,
                    machine_name=str(raw_msg.get("machine_name") or machine_id),
                    os_info=str(raw_msg.get("os_info") or "Unknown OS"),
                    cpu_percent=float(raw_msg.get("cpu_percent") or 0.0),
                    ram_percent=float(raw_msg.get("ram_percent") or 0.0),
                    websocket=websocket,
                    loop=loop,
                )
                await websocket.send_json({"type": "registered", "machine_id": machine_id})

            elif msg_type == "heartbeat":
                mid = str(raw_msg.get("machine_id") or machine_id or "").strip()
                if mid:
                    worker_hub.update_heartbeat(
                        mid,
                        cpu_percent=raw_msg.get("cpu_percent"),
                        ram_percent=raw_msg.get("ram_percent"),
                        os_info=raw_msg.get("os_info"),
                    )
                    await websocket.send_json({"type": "heartbeat_ack", "machine_id": mid})

            elif msg_type == "run_log":
                run_id = raw_msg.get("run_id")
                if run_id is not None:
                    run = process_manager.get_run(int(run_id))
                    if run is not None:
                        run.append_log(
                            str(raw_msg.get("text") or ""),
                            level=raw_msg.get("level"),
                        )

            elif msg_type == "live_frame":
                run_id = raw_msg.get("run_id")
                b64 = raw_msg.get("jpeg_b64")
                if run_id is not None and isinstance(b64, str) and b64:
                    try:
                        frame_bytes = base64.b64decode(b64)
                        worker_hub.set_latest_frame(int(run_id), frame_bytes)
                    except Exception:
                        pass

            elif msg_type == "run_finished":
                run_id_val = raw_msg.get("run_id")
                if run_id_val is not None:
                    rid = int(run_id_val)
                    mid = str(raw_msg.get("machine_id") or machine_id or "").strip()
                    saved_key = _remote_run_api_keys.pop(rid, "")
                    if mid:
                        worker_hub.release_worker_from_run(mid, rid)
                    worker_hub.clear_run_frames(rid)
                    process_manager.complete_remote_run(
                        rid,
                        status=raw_msg.get("status"),
                        returncode=raw_msg.get("returncode"),
                        api_url=API_URL,
                        api_key=saved_key,
                        error_message=raw_msg.get("error_message"),
                    )

    except WebSocketDisconnect:
        pass
    except Exception as exc:
        print(f"[ws/worker] Connection closed ({machine_id}): {exc}")
    finally:
        if machine_id:
            orphaned_run_id = worker_hub.mark_offline(machine_id, websocket=websocket)
            if orphaned_run_id is not None:
                saved_key = _remote_run_api_keys.pop(orphaned_run_id, "")
                process_manager.complete_remote_run(
                    orphaned_run_id,
                    status="failed",
                    returncode=1,
                    api_url=API_URL,
                    api_key=saved_key,
                    error_message=f"Worker '{machine_id}' disconnected unexpectedly.",
                )


@app.websocket("/ws/ai-bridge")
async def ai_bridge_websocket(websocket: WebSocket) -> None:
    """
    Bidirectional WebSocket tunnel bridging remote workers over Cloud Run HTTPS/WSS (443)
    directly to internal ``ws://{AI_SERVER_HOST}:{AI_SERVER_PORT}/api`` with extended
    keepalive timeouts and graceful frame flushing before close.
    """
    await websocket.accept()
    target_host = "127.0.0.1" if AI_SERVER_HOST in ("", "0.0.0.0") else AI_SERVER_HOST
    query = websocket.url.query
    upstream_url = f"ws://{target_host}:{AI_SERVER_PORT}/api" + (f"?{query}" if query else "")
    closed_cleanly = False

    try:
        async with websockets.connect(
            upstream_url,
            max_size=None,
            ping_interval=20,
            ping_timeout=120,
            close_timeout=10,
        ) as upstream:
            async def _client_to_upstream() -> None:
                try:
                    while True:
                        msg = await websocket.receive()
                        if msg.get("type") == "websocket.disconnect":
                            break
                        if msg.get("text") is not None:
                            await upstream.send(msg["text"])
                        elif msg.get("bytes") is not None:
                            await upstream.send(msg["bytes"])
                except WebSocketDisconnect:
                    pass

            async def _upstream_to_client() -> None:
                nonlocal closed_cleanly
                try:
                    async for data in upstream:
                        if isinstance(data, bytes):
                            await websocket.send_bytes(data)
                        else:
                            await websocket.send_text(str(data))
                except (websockets.exceptions.ConnectionClosed, WebSocketDisconnect):
                    pass
                finally:
                    try:
                        await websocket.close(code=1000)
                        closed_cleanly = True
                    except Exception:
                        pass

            t_in = asyncio.create_task(_client_to_upstream())
            t_out = asyncio.create_task(_upstream_to_client())
            done, pending = await asyncio.wait(
                {t_in, t_out},
                return_when=asyncio.FIRST_COMPLETED,
            )
            if t_in in done and t_out in pending:
                # Allow any final buffered upstream frame (e.g. task-complete) to flush
                try:
                    await asyncio.wait_for(asyncio.shield(t_out), timeout=1.0)
                except (asyncio.TimeoutError, Exception):
                    pass
            for task in pending:
                if not task.done():
                    task.cancel()
                    try:
                        await task
                    except (asyncio.CancelledError, WebSocketDisconnect):
                        pass
            for task in done:
                exc = task.exception()
                if exc and not isinstance(exc, (WebSocketDisconnect, asyncio.CancelledError)):
                    raise exc
    except Exception as exc:
        print(f"[ws/ai-bridge] Tunnel error to {upstream_url}: {exc}")
        if not closed_cleanly:
            try:
                await websocket.close(code=1011)
            except Exception:
                pass


# ---------------------------------------------------------------------------
# Scheduled Triggers (Cron) proxy endpoints
# ---------------------------------------------------------------------------

@app.get("/api/schedules")
async def list_schedules_proxy(x_api_key: Optional[str] = Header(default=None)) -> Any:
    """List scheduled cron triggers from the API server."""
    api_key = _require_api_key(x_api_key)
    return _proxy_get("/schedules", api_key)


@app.post("/api/schedules", status_code=status.HTTP_201_CREATED)
async def create_schedule_proxy(
    payload: Dict[str, Any] = Body(...),
    x_api_key: Optional[str] = Header(default=None),
    _role: str = Depends(require_role(["DEVELOPER", "ADMIN"])),
) -> Any:
    """Create a recurring cron trigger on the API server."""
    api_key = _require_api_key(x_api_key)
    try:
        resp = requests.post(
            f"{API_URL}/schedules",
            json=payload,
            headers={"X-API-Key": api_key},
            timeout=15,
        )
    except requests.RequestException as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"API server unreachable at {API_URL}: {exc}",
        )
    if resp.status_code not in (200, 201):
        raise HTTPException(status_code=resp.status_code, detail=_safe_detail(resp))
    return resp.json()


@app.patch("/api/schedules/{schedule_id}")
async def update_schedule_proxy(
    schedule_id: int,
    payload: Dict[str, Any] = Body(...),
    x_api_key: Optional[str] = Header(default=None),
    _role: str = Depends(require_role(["DEVELOPER", "ADMIN"])),
) -> Any:
    """Enable/disable or update a cron schedule on the API server."""
    api_key = _require_api_key(x_api_key)
    try:
        resp = requests.patch(
            f"{API_URL}/schedules/{schedule_id}",
            json=payload,
            headers={"X-API-Key": api_key},
            timeout=15,
        )
    except requests.RequestException as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"API server unreachable at {API_URL}: {exc}",
        )
    if resp.status_code != 200:
        raise HTTPException(status_code=resp.status_code, detail=_safe_detail(resp))
    return resp.json()


@app.delete("/api/schedules/{schedule_id}")
async def delete_schedule_proxy(
    schedule_id: int,
    x_api_key: Optional[str] = Header(default=None),
    _role: str = Depends(require_role(["DEVELOPER", "ADMIN"])),
) -> Any:
    """Delete a cron schedule from the API server."""
    api_key = _require_api_key(x_api_key)
    try:
        resp = requests.delete(
            f"{API_URL}/schedules/{schedule_id}",
            headers={"X-API-Key": api_key},
            timeout=15,
        )
    except requests.RequestException as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"API server unreachable at {API_URL}: {exc}",
        )
    if resp.status_code != 200:
        raise HTTPException(status_code=resp.status_code, detail=_safe_detail(resp))
    return resp.json()


# ---------------------------------------------------------------------------
# Runtime System Settings proxy endpoints
# ---------------------------------------------------------------------------

_FALLBACK_PROVIDER_MODELS: Dict[str, List[str]] = {
    "gemini": ["gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"],
    "openai": ["gpt-4o", "gpt-4o-mini", "gpt-4.1"],
    "kimi_k3": ["kimi-k3", "moonshotai/kimi-k2.5", "kimi-k2-0711-preview"],
    "ollama": ["hermes3", "llama3.2-vision", "qwen2.5vl"],
}


async def _fetch_provider_models(provider: str) -> Tuple[List[str], str]:
    """
    Fetch available model names for a Vision LLM provider from its upstream API.

    Uses ``httpx.AsyncClient(timeout=8.0)`` and falls back gracefully to
    ``_FALLBACK_PROVIDER_MODELS[provider]`` when credentials are missing or an
    upstream HTTP/parsing error occurs (never exposing API keys).
    """
    fallback = list(_FALLBACK_PROVIDER_MODELS[provider])
    models: List[str] = []

    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            if provider == "gemini":
                api_key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
                if not api_key:
                    return fallback, "fallback"
                resp = await client.get(
                    "https://generativelanguage.googleapis.com/v1beta/models",
                    headers={"x-goog-api-key": api_key},
                )
                resp.raise_for_status()
                data = resp.json()
                for item in data.get("models") or []:
                    if not isinstance(item, dict):
                        continue
                    methods = item.get("supportedGenerationMethods") or []
                    raw_name = str(item.get("name") or "").strip()
                    if raw_name and "generateContent" in methods:
                        models.append(raw_name[7:] if raw_name.startswith("models/") else raw_name)

            elif provider == "openai":
                api_key = (os.getenv("OPENAI_API_KEY") or "").strip()
                if not api_key:
                    return fallback, "fallback"
                base_url = (os.getenv("OPENAI_BASE_URL") or "https://api.openai.com/v1").strip().rstrip("/")
                resp = await client.get(
                    f"{base_url}/models",
                    headers={"Authorization": f"Bearer {api_key}"},
                )
                resp.raise_for_status()
                data = resp.json()
                for item in data.get("data") or []:
                    if isinstance(item, dict) and item.get("id"):
                        models.append(str(item["id"]).strip())

            elif provider == "kimi_k3":
                api_key = (os.getenv("KIMI_API_KEY") or os.getenv("MOONSHOT_API_KEY") or "").strip()
                if not api_key:
                    return fallback, "fallback"
                raw_base = (os.getenv("KIMI_BASE_URL") or "").strip().rstrip("/")
                if raw_base:
                    base_url = raw_base
                elif api_key.startswith("sk-or-"):
                    base_url = "https://openrouter.ai/api/v1"
                else:
                    base_url = "https://api.moonshot.cn/v1"
                resp = await client.get(
                    f"{base_url}/models",
                    headers={"Authorization": f"Bearer {api_key}"},
                )
                resp.raise_for_status()
                data = resp.json()
                for item in data.get("data") or []:
                    if isinstance(item, dict) and item.get("id"):
                        models.append(str(item["id"]).strip())

            elif provider == "ollama":
                ollama_base = (os.getenv("WEBAI_OLLAMA_URL") or OLLAMA_URL or "http://localhost:11434").strip().rstrip("/")
                resp = await client.get(f"{ollama_base}/api/tags")
                resp.raise_for_status()
                data = resp.json()
                for item in data.get("models") or []:
                    if isinstance(item, dict) and item.get("name"):
                        models.append(str(item["name"]).strip())
    except (httpx.HTTPError, KeyError, ValueError, TypeError) as exc:
        print(f"[WARN] Failed to fetch models for provider '{provider}': {type(exc).__name__}")
        return fallback, "fallback"

    unique_models = list(dict.fromkeys(m for m in models if m))
    if not unique_models:
        return fallback, "fallback"
    return unique_models, "live"


@app.get("/api/settings/models")
async def get_provider_models(
    provider: str,
    x_api_key: Optional[str] = Header(default=None),
) -> Dict[str, Any]:
    """Return live or fallback model options for the requested Vision LLM provider."""
    _ = x_api_key
    normalized = (provider or "").strip().lower()
    if normalized == "kimi":
        normalized = "kimi_k3"
    if normalized not in _FALLBACK_PROVIDER_MODELS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported provider '{provider}'. Supported providers: {sorted(_FALLBACK_PROVIDER_MODELS)}",
        )
    models, source = await _fetch_provider_models(normalized)
    return {"provider": normalized, "models": models, "source": source}


@app.get("/api/settings")
async def get_system_settings(x_api_key: Optional[str] = Header(default=None)) -> Any:
    """Proxy GET /settings to the API server to load dynamic runtime configuration."""
    headers = {"X-API-Key": x_api_key} if x_api_key else {}
    try:
        resp = requests.get(f"{API_URL}/settings", headers=headers, timeout=15)
    except requests.RequestException as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"API server unreachable at {API_URL}: {exc}",
        )
    if resp.status_code != 200:
        raise HTTPException(status_code=resp.status_code, detail=_safe_detail(resp))
    return resp.json()


@app.put("/api/settings")
async def update_system_settings(
    payload: Dict[str, Any] = Body(...),
    x_api_key: Optional[str] = Header(default=None),
    _role: str = Depends(require_role(["ADMIN"])),
) -> Any:
    """Proxy PUT /settings to the API server (restricted to ADMIN role)."""
    headers = {"X-API-Key": x_api_key} if x_api_key else {}
    try:
        resp = requests.put(
            f"{API_URL}/settings",
            json=payload,
            headers=headers,
            timeout=15,
        )
    except requests.RequestException as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"API server unreachable at {API_URL}: {exc}",
        )
    if resp.status_code != 200:
        raise HTTPException(status_code=resp.status_code, detail=_safe_detail(resp))
    return resp.json()


# ---------------------------------------------------------------------------
# Upgrades & Security Control Plane
# ---------------------------------------------------------------------------


class SecurityScanRequest(BaseModel):
    """Payload for triggering a unified security scan across selected tiers."""

    tiers: Optional[List[str]] = None


class SecuritySuppressionCreateRequest(BaseModel):
    """Payload for creating or updating a GitHub-style security alert dismissal."""

    source: str
    issue_id: str
    target: str
    tier: str = "codebase"
    reason: str
    comment: Optional[str] = ""


class UpgradeRunRequest(BaseModel):
    """Payload for executing the 5-gate ephemeral sandbox upgrade check."""

    target: str
    target_version: str
    tier: str = "dashboard"
    dry_run: bool = False


class UpgradeApproveRequest(BaseModel):
    """Payload for approving a 5/5 green upgrade run on a review branch."""

    run_id: str
    branch_name: Optional[str] = None


class UpgradeRejectRequest(BaseModel):
    """Payload for rejecting a candidate upgrade run."""

    run_id: str
    reason: Optional[str] = None


@app.post("/api/security/scan")
async def run_security_scan_endpoint(
    payload: Optional[SecurityScanRequest] = Body(default=None),
    x_api_key: Optional[str] = Header(default=None),
    _role: str = Depends(require_role(["DEVELOPER", "ADMIN"])),
) -> Dict[str, Any]:
    """Run unified security scan (`pip-audit`, `bandit`, `trivy`) in a worker thread."""
    _require_api_key(x_api_key)
    tiers = payload.tiers if payload is not None else None
    return await asyncio.to_thread(security_scanner.run_security_scan, tiers=tiers)


@app.get("/api/security/suppressions")
async def list_security_suppressions_endpoint(
    x_api_key: Optional[str] = Header(default=None),
    _role: str = Depends(require_role(["DEVELOPER", "ADMIN"])),
) -> Dict[str, Any]:
    """List persisted GitHub-style security alert suppressions."""
    _require_api_key(x_api_key)
    suppressions = await asyncio.to_thread(security_scanner.load_suppressions)
    return {
        "suppressions": suppressions,
        "count": len(suppressions),
        "reasons_by_source": security_scanner.DISMISSAL_REASONS_BY_SOURCE,
        "comment_required_reasons": list(security_scanner.COMMENT_REQUIRED_REASONS),
    }


@app.post("/api/security/suppressions")
async def create_security_suppression_endpoint(
    payload: SecuritySuppressionCreateRequest,
    x_api_key: Optional[str] = Header(default=None),
    role: str = Depends(require_role(["ADMIN"])),
) -> Dict[str, Any]:
    """Dismiss a security alert using GitHub-style reason validation (ADMIN only)."""
    _require_api_key(x_api_key)
    try:
        entry = await asyncio.to_thread(
            security_scanner.save_suppression,
            source=payload.source,
            issue_id=payload.issue_id,
            target=payload.target,
            tier=payload.tier,
            reason=payload.reason,
            comment=payload.comment or "",
            dismissed_by=role,
        )
    except security_scanner.SuppressionValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    return {"suppression": entry}


@app.delete("/api/security/suppressions/{suppression_id}")
async def delete_security_suppression_endpoint(
    suppression_id: str,
    x_api_key: Optional[str] = Header(default=None),
    _role: str = Depends(require_role(["ADMIN"])),
) -> Dict[str, Any]:
    """Restore a dismissed security alert by removing its suppression (ADMIN only)."""
    _require_api_key(x_api_key)
    try:
        removed = await asyncio.to_thread(
            security_scanner.remove_suppression,
            suppression_id=suppression_id,
        )
    except security_scanner.SuppressionNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    return {"restored": True, "suppression": removed}


@app.get("/api/upgrades/scan")
async def scan_available_upgrades_endpoint(
    check_pypi: bool = True,
    x_api_key: Optional[str] = Header(default=None),
    _role: str = Depends(require_role(["DEVELOPER", "ADMIN"])),
) -> Dict[str, Any]:
    """Scan current vs. available runtime and package versions across all tiers."""
    _require_api_key(x_api_key)
    return await asyncio.to_thread(
        upgrade_checker.scan_available_upgrades,
        check_pypi=check_pypi,
    )


@app.post("/api/upgrades/run")
async def run_upgrade_sandbox_endpoint(
    payload: UpgradeRunRequest,
    x_api_key: Optional[str] = Header(default=None),
    _role: str = Depends(require_role(["DEVELOPER", "ADMIN"])),
) -> Dict[str, Any]:
    """Execute the isolated 5-gate upgrade sandbox for a target package/runtime."""
    _require_api_key(x_api_key)
    target = (payload.target or "").strip()
    target_version = (payload.target_version or "").strip()
    tier = (payload.tier or "dashboard").strip() or "dashboard"
    if not target or not target_version:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Both 'target' and 'target_version' must be non-empty strings.",
        )
    try:
        return await asyncio.to_thread(
            upgrade_checker.run_upgrade_sandbox,
            target=target,
            target_version=target_version,
            tier=tier,
            dry_run=payload.dry_run,
        )
    except upgrade_checker.UpgradeCheckerError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@app.post("/api/upgrades/approve")
async def approve_upgrade_endpoint(
    payload: UpgradeApproveRequest,
    x_api_key: Optional[str] = Header(default=None),
    _role: str = Depends(require_role(["ADMIN"])),
) -> Dict[str, Any]:
    """Approve a 5/5 green upgrade run and prepare its changes on a branch (ADMIN only)."""
    _require_api_key(x_api_key)
    run_id = (payload.run_id or "").strip()
    if not run_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="'run_id' must be a non-empty string.",
        )
    branch_name = payload.branch_name.strip() if payload.branch_name else None
    try:
        return await asyncio.to_thread(
            upgrade_checker.approve_upgrade,
            run_id=run_id,
            branch_name=branch_name,
        )
    except upgrade_checker.UpgradeNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except upgrade_checker.UpgradeGateBlockedError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except upgrade_checker.UpgradeCheckerError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@app.post("/api/upgrades/reject")
async def reject_upgrade_endpoint(
    payload: UpgradeRejectRequest,
    x_api_key: Optional[str] = Header(default=None),
    _role: str = Depends(require_role(["DEVELOPER", "ADMIN"])),
) -> Dict[str, Any]:
    """Mark a sandbox upgrade run as rejected and lock it against approval."""
    _require_api_key(x_api_key)
    run_id = (payload.run_id or "").strip()
    if not run_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="'run_id' must be a non-empty string.",
        )
    try:
        return await asyncio.to_thread(
            upgrade_checker.reject_upgrade,
            run_id=run_id,
            reason=payload.reason,
        )
    except upgrade_checker.UpgradeNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except upgrade_checker.UpgradeCheckerError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


# ---------------------------------------------------------------------------
# Static front-end (mounted last so /api routes take precedence)
# ---------------------------------------------------------------------------

app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")


if __name__ == "__main__":
    print("=" * 60)
    print(" WebAI Dashboard Server")
    print("=" * 60)
    print(f" Dashboard: http://{DASHBOARD_HOST}:{DASHBOARD_PORT}")
    print(f" API server: {API_URL}")
    print(f" AI server probe: {AI_SERVER_HOST}:{AI_SERVER_PORT}")
    print("=" * 60)
    uvicorn.run(app, host=DASHBOARD_HOST, port=DASHBOARD_PORT)
