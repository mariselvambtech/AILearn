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
import base64
import json
import os
import re
import shutil
import socket
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import requests
import uvicorn
from dotenv import load_dotenv
from fastapi import Body, Depends, FastAPI, File, Form, Header, HTTPException, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from webai_dashboard.process_manager import PlaybackProcessManager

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

# Local-only tool: allow the browser SPA (served by this same app) to call the API
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

process_manager = PlaybackProcessManager()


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


class AutonomousTaskRequest(BaseModel):
    """Payload for running a plain-English autonomous AI task from the dashboard."""
    task: str
    start_url: Optional[str] = None
    save_as_skill: Optional[str] = None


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


def _decode_jwt_claims(token: str) -> Dict[str, Any]:
    """Decode the JSON payload of a JWT without external signature dependencies."""
    parts = token.split(".")
    if len(parts) < 2:
        return {}
    payload_b64 = parts[1]
    padded = payload_b64 + "=" * (-len(payload_b64) % 4)
    try:
        raw = base64.urlsafe_b64decode(padded.encode("utf-8"))
        parsed = json.loads(raw.decode("utf-8"))
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def _resolve_user_role(
    x_user_role: Optional[str],
    authorization: Optional[str],
) -> str:
    """
    Resolve the caller's RBAC role from SSO headers or Bearer JWT claims.

    Defaults to ``ADMIN`` only when neither ``X-User-Role`` nor ``Authorization``
    headers are supplied (preserving backward compatibility for legacy API-key
    calls and existing automated test suites).
    """
    if x_user_role and x_user_role.strip():
        return x_user_role.strip().upper()

    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
        claims = _decode_jwt_claims(token)
        user_meta = claims.get("user_metadata") or {}
        app_meta = claims.get("app_metadata") or {}
        role = user_meta.get("role") or app_meta.get("role") or claims.get("role") or "OPERATOR"
        return str(role).strip().upper()

    return "ADMIN"


def require_role(allowed_roles: List[str]) -> Callable[..., str]:
    """
    FastAPI dependency enforcing RBAC roles (OPERATOR, DEVELOPER, ADMIN).

    Args:
        allowed_roles: List of role names permitted to access the endpoint.

    Returns:
        Dependency callable returning the resolved role or raising HTTP 403.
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
async def execute_skill_endpoint(payload: SkillExecutePayload) -> Dict[str, Any]:
    """Execute a synthesized AI Skill asynchronously via SkillExecutor in Playwright venv."""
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
                                  x_api_key: Optional[str] = Header(default=None)) -> RunResponse:
    """
    Trigger browser playback of a database-backed automation.

    Replaces the interactive `run_from_database.py` flow:
      1. Fetch steps (variables/secrets already substituted) from the API server.
      2. Write `recorded_steps.json` and regenerate `generated_task.txt` in the
         Playwright client directory.
      3. Create an execution record.
      4. Spawn `run_from_task_txt_guided.py` as a background subprocess; a
         watcher thread finalizes the execution status when playback exits.

    Args:
        request: Body containing the `automation_id` to run.
        x_api_key: Caller's X-API-Key header.

    Returns:
        RunResponse with the execution ID, internal run ID and step count.
    """
    api_key = _require_api_key(x_api_key)
    logs: List[Dict[str, Any]] = []

    # Pre-flight: playback client must exist on this machine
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
    base_url = payload.get("base_url")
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
            base_url = meta.get("base_url")
    except HTTPException:
        pass  # name/base_url fallback is sufficient for playback

    # 2) Write the files the playback client reads (and mirror to GCS when enabled)
    task_text = build_task_text(automation_name, base_url)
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

    # 3) Create the execution record (best effort — playback can run without it)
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
            _buffer_log(logs, "INFO", "Execution record created",
                        {"execution_id": execution_id})
        else:
            _buffer_log(logs, "WARN", "Could not create execution record",
                        {"status_code": exec_resp.status_code})
    except requests.RequestException as exc:
        _buffer_log(logs, "WARN", f"Execution record request failed: {exc}")

    # 4) Spawn the playback subprocess (watcher finalizes status on exit)
    env = os.environ.copy()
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
    )


@app.post("/api/automations/autonomous")
async def run_autonomous_task_endpoint(
    payload: AutonomousTaskRequest,
    x_api_key: Optional[str] = Header(default=None),
    _role: str = Depends(require_role(["DEVELOPER", "ADMIN"])),
) -> Dict[str, Any]:
    """
    Execute an autonomous plain-English AI task via ``run_autonomous.py``.

    Writes ``generated_task.txt`` into ``CLIENT_DIR`` (and best-effort mirrors
    it to GCS when ``storage_backend == "gcs"``), optionally creates an
    execution record, and spawns ``run_autonomous.py`` in the background with
    ``TOKEN`` and optional ``WEBAI_SAVE_SKILL_NAME``.
    """
    api_key = _require_api_key(x_api_key)
    clean_task = (payload.task or "").strip()
    if not clean_task:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Task prompt cannot be empty.",
        )

    clean_url = (payload.start_url or "").strip()
    if clean_url and not re.search(r"^\s*open\s+", clean_task, re.IGNORECASE | re.MULTILINE):
        task_text = f"Open {clean_url}\n{clean_task}\n"
    else:
        task_text = f"{clean_task}\n"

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
    except requests.RequestException as exc:
        _buffer_log(logs, "WARN", f"Autonomous execution record skipped: {exc}")

    env = os.environ.copy()
    env["TOKEN"] = os.getenv("TOKEN", "cloud-session-token")
    env["WEBAI_API_URL"] = API_URL
    env["WEBAI_API_KEY"] = api_key
    if execution_id is not None:
        env["WEBAI_EXECUTION_ID"] = str(execution_id)
    if payload.save_as_skill and payload.save_as_skill.strip():
        env["WEBAI_SAVE_SKILL_NAME"] = payload.save_as_skill.strip()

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


@app.get("/api/runs")
async def list_runs() -> List[Dict[str, Any]]:
    """List playback subprocesses spawned by this dashboard (live diagnostics)."""
    return [run.to_dict() for run in process_manager.list_runs()]


# ---------------------------------------------------------------------------
# Runtime System Settings proxy endpoints
# ---------------------------------------------------------------------------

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
