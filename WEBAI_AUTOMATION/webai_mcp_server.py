"""
Isolated, Multi-User-Safe Model Context Protocol (MCP) Gateway for WebAI.

This module provides a stateless/session-isolated thin MCP wrapper so external
IDE or agent clients (Claude Desktop, Cursor, Cline, Roo Code) can submit, poll,
and retrieve artifacts for WebAI tasks over ``stdio`` or ``streamable-http`` / ``sse``
without sharing global Playwright ``page`` objects, ``ref_map`` dictionaries, or
hardcoded output filenames (e.g. ``extracted_data.txt``).

Each tool call receives an isolated ``task_id`` and delegates execution to the
WebAI API / dashboard orchestrator (``WEBAI_API_URL``, default
``http://localhost:8000``) or an injected async runner under an
``asyncio.Semaphore`` concurrency cap (``WEBAI_MCP_MAX_CONCURRENCY``, default ``5``).
"""
from __future__ import annotations

import argparse
import asyncio
from dataclasses import dataclass, field
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
from typing import Any, Callable, Dict, List, Optional, Protocol, Sequence, Tuple, Union
from urllib.parse import urlsplit
import uuid

import httpx

MCP_SDK_AVAILABLE: bool = importlib.util.find_spec("mcp") is not None

DEFAULT_API_URL: str = "http://localhost:8000"
DEFAULT_MAX_CONCURRENCY: int = 5
MAX_TASK_LENGTH: int = 8000
MAX_URL_LENGTH: int = 2048
MAX_SUMMARY_CHARS: int = 4000
_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
_DEFAULT_ARTIFACTS_ROOT: Path = (Path(__file__).resolve().parent / "mcp_artifacts").resolve(strict=False)

TOOL_SCHEMAS: Dict[str, Dict[str, Any]] = {
    "run_webai_task": {
        "type": "object",
        "properties": {
            "task": {
                "type": "string",
                "minLength": 1,
                "maxLength": MAX_TASK_LENGTH,
                "description": "Plain-English automation instruction for WebAI.",
            },
            "url": {
                "type": "string",
                "default": "",
                "maxLength": MAX_URL_LENGTH,
                "description": "Optional starting http(s) URL.",
            },
            "aria_snapshot_mode": {
                "type": "boolean",
                "default": True,
                "description": "Whether to enable aria_snapshot planning for this isolated run.",
            },
            "session_id": {
                "type": ["string", "null"],
                "default": None,
                "description": "Optional isolated session identifier (alphanumeric, '_' or '-').",
            },
        },
        "required": ["task"],
        "additionalProperties": False,
    },
    "get_task_status": {
        "type": "object",
        "properties": {
            "task_id": {
                "type": "string",
                "minLength": 1,
                "maxLength": 128,
                "description": "Unique task_id returned by run_webai_task.",
            },
        },
        "required": ["task_id"],
        "additionalProperties": False,
    },
    "list_task_artifacts": {
        "type": "object",
        "properties": {
            "task_id": {
                "type": "string",
                "minLength": 1,
                "maxLength": 128,
                "description": "Unique task_id whose scoped artifacts should be listed.",
            },
        },
        "required": ["task_id"],
        "additionalProperties": False,
    },
}


class TaskRunnerProtocol(Protocol):
    """Protocol for injectable or HTTP-backed WebAI task runners."""

    async def submit_task(
        self,
        *,
        task_id: str,
        task: str,
        url: str,
        aria_snapshot_mode: bool,
        session_id: Optional[str],
    ) -> Dict[str, Any]:
        """Dispatch an isolated WebAI task and return run metadata and outputs."""


@dataclass
class TaskRecord:
    """Isolated per-task execution record scoped strictly to one ``task_id``."""

    task_id: str
    task: str
    url: str = ""
    aria_snapshot_mode: bool = True
    session_id: Optional[str] = None
    run_id: Optional[Union[int, str]] = None
    status: str = "queued"
    result: Any = None
    extracted_data: Any = None
    artifact_paths: List[Dict[str, Any]] = field(default_factory=list)
    error: Optional[str] = None


def _resolve_max_concurrency(explicit: Optional[int] = None) -> int:
    """Parse ``WEBAI_MCP_MAX_CONCURRENCY`` safely, enforcing an integer >= 1."""
    if explicit is not None:
        if isinstance(explicit, bool) or not isinstance(explicit, int) or explicit < 1:
            raise ValueError(f"max_concurrency must be an integer >= 1, got {explicit!r}.")
        return explicit

    raw_env = os.getenv("WEBAI_MCP_MAX_CONCURRENCY", str(DEFAULT_MAX_CONCURRENCY)).strip()
    try:
        parsed = int(raw_env)
    except (TypeError, ValueError):
        return DEFAULT_MAX_CONCURRENCY
    return max(1, parsed)


def _validate_task(task: Any) -> str:
    """Validate and normalize the incoming natural-language task prompt."""
    if not isinstance(task, str):
        raise ValueError("task must be a non-empty string.")
    if "\x00" in task:
        raise ValueError("task contains invalid null bytes.")
    clean = task.strip()
    if not clean:
        raise ValueError("task must not be empty or whitespace.")
    if len(clean) > MAX_TASK_LENGTH:
        raise ValueError(f"task exceeds maximum length of {MAX_TASK_LENGTH} characters.")
    return clean


def _validate_url(url: Any) -> str:
    """Validate optional starting URL, allowing empty string or http(s) URLs only."""
    if url is None:
        return ""
    if not isinstance(url, str):
        raise ValueError("url must be a string.")
    if "\x00" in url or "\n" in url or "\r" in url:
        raise ValueError("url contains invalid control characters.")
    clean = url.strip()
    if not clean:
        return ""
    if len(clean) > MAX_URL_LENGTH:
        raise ValueError(f"url exceeds maximum length of {MAX_URL_LENGTH} characters.")
    parsed = urlsplit(clean)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise ValueError("url must be empty or a valid http:// or https:// URL.")
    return clean


def _validate_identifier(
    value: Any,
    field_name: str,
    *,
    required: bool = False,
) -> Optional[str]:
    """
    Validate ``task_id`` / ``session_id`` strictly to prevent path traversal or injection.

    Rejects empty values when required, ``..``, slashes, leading dots, null bytes,
    whitespace, or strings over 128 characters.
    """
    if value is None:
        if required:
            raise ValueError(f"{field_name} is required and must be a valid identifier.")
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string.")
    if "\x00" in value or "/" in value or "\\" in value or ".." in value:
        raise ValueError(f"{field_name} contains disallowed path or traversal characters.")
    clean = value.strip()
    if not clean or clean != value or not _SAFE_ID_RE.match(clean):
        raise ValueError(
            f"{field_name} must match ^[A-Za-z0-9][A-Za-z0-9_-]{{0,127}}$ with no path traversal."
        )
    return clean


def _bounded_summary(value: Any, max_chars: int = MAX_SUMMARY_CHARS) -> str:
    """Serialize any result/error object into a bounded human-readable summary string."""
    if value is None:
        return ""
    if isinstance(value, str):
        text = value
    else:
        try:
            text = json.dumps(value, ensure_ascii=False, default=str)
        except (TypeError, ValueError):
            text = str(value)
    if len(text) <= max_chars:
        return text
    return text[: max(0, max_chars - 3)] + "..."


def _validate_scoped_artifact_entry(
    entry: Any,
    task_scope_dir: Path,
    run_id: Optional[Union[int, str]],
) -> Optional[Dict[str, Any]]:
    """
    Validate an artifact descriptor so filesystem paths never escape ``task_scope_dir``.

    HTTP-only descriptors with ``download_url`` scoped to ``/api/runs/{run_id}/`` are
    permitted without a local ``path``. Any unsafe or cross-task path is discarded.
    """
    if isinstance(entry, (str, Path)):
        raw_path = str(entry)
        meta: Dict[str, Any] = {}
    elif isinstance(entry, dict):
        raw_path_val = entry.get("path")
        raw_path = str(raw_path_val) if raw_path_val is not None else ""
        meta = dict(entry)
    else:
        return None

    scope_resolved = task_scope_dir.resolve(strict=False)
    if raw_path:
        if "\x00" in raw_path:
            return None
        candidate_path = Path(raw_path)
        if ".." in candidate_path.parts:
            return None
        resolved = (
            candidate_path.resolve(strict=False)
            if candidate_path.is_absolute()
            else (scope_resolved / candidate_path).resolve(strict=False)
        )
        if not resolved.is_relative_to(scope_resolved):
            return None

        sanitized: Dict[str, Any] = {
            "filename": os.path.basename(str(meta.get("filename") or resolved.name)),
            "path": str(resolved),
        }
        if meta.get("content_type"):
            sanitized["content_type"] = str(meta["content_type"])
        if isinstance(meta.get("size_bytes"), int) and not isinstance(meta.get("size_bytes"), bool):
            sanitized["size_bytes"] = meta["size_bytes"]
        if meta.get("download_url"):
            sanitized["download_url"] = str(meta["download_url"])
        return sanitized

    download_url = str(meta.get("download_url") or "").strip()
    if download_url and run_id is not None and f"/runs/{run_id}/" in download_url:
        sanitized_remote: Dict[str, Any] = {
            "filename": os.path.basename(str(meta.get("filename") or f"run_{run_id}_export")),
            "download_url": download_url,
        }
        if meta.get("content_type"):
            sanitized_remote["content_type"] = str(meta["content_type"])
        if isinstance(meta.get("size_bytes"), int) and not isinstance(meta.get("size_bytes"), bool):
            sanitized_remote["size_bytes"] = meta["size_bytes"]
        return sanitized_remote

    return None


class HttpOrchestratorRunner:
    """Async HTTP client delegating isolated tasks to the WebAI orchestrator API."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        timeout_sec: float = 30.0,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ) -> None:
        raw_url = (base_url or os.getenv("WEBAI_API_URL") or DEFAULT_API_URL).strip()
        self.base_url = raw_url.rstrip("/")
        self.api_key = (
            api_key
            if api_key is not None
            else (os.getenv("WEBAI_API_KEY") or os.getenv("WEBAI_DEFAULT_API_KEY") or "")
        ).strip()
        self.timeout_sec = float(timeout_sec)
        self.transport = transport

    def _headers(self) -> Dict[str, str]:
        headers = {"Accept": "application/json"}
        if self.api_key:
            headers["X-API-Key"] = self.api_key
        return headers

    def _client(self) -> httpx.AsyncClient:
        kwargs: Dict[str, Any] = {"timeout": self.timeout_sec}
        if self.transport is not None:
            kwargs["transport"] = self.transport
        return httpx.AsyncClient(**kwargs)

    async def submit_task(
        self,
        *,
        task_id: str,
        task: str,
        url: str,
        aria_snapshot_mode: bool,
        session_id: Optional[str],
    ) -> Dict[str, Any]:
        """Submit an autonomous WebAI task to ``POST /api/automations/autonomous``."""
        payload: Dict[str, Any] = {
            "task": task,
            "start_url": url or None,
            "options": {
                "task_id": task_id,
                "aria_snapshot_mode": bool(aria_snapshot_mode),
                "session_id": session_id,
            },
        }
        async with self._client() as client:
            response = await client.post(
                f"{self.base_url}/api/automations/autonomous",
                json=payload,
                headers=self._headers(),
            )
            response.raise_for_status()
            data = response.json()
        if not isinstance(data, dict):
            raise ValueError("Orchestrator returned non-object JSON payload.")

        run_id = data.get("run_id")
        export_list = list(data.get("artifact_paths") or [])
        if isinstance(data.get("export_file"), dict):
            export_meta = dict(data["export_file"])
            if run_id is not None and not export_meta.get("download_url"):
                export_meta["download_url"] = f"{self.base_url}/api/runs/{run_id}/export"
            export_list.append(export_meta)

        return {
            "run_id": run_id,
            "status": str(data.get("status") or "started"),
            "result": data.get("result") if data.get("result") is not None else data.get("message"),
            "extracted_data": data.get("extracted_data"),
            "artifact_paths": export_list,
        }

    async def fetch_status(
        self,
        *,
        task_id: str,
        run_id: Union[int, str],
    ) -> Dict[str, Any]:
        """Poll live execution status and bounded output from ``GET /api/runs/{run_id}/live``."""
        async with self._client() as client:
            response = await client.get(
                f"{self.base_url}/api/runs/{run_id}/live",
                headers=self._headers(),
            )
            response.raise_for_status()
            data = response.json()
        if not isinstance(data, dict):
            raise ValueError("Orchestrator /live returned non-object JSON payload.")

        output_data = data.get("output_data") if isinstance(data.get("output_data"), dict) else {}
        artifacts: List[Dict[str, Any]] = []
        if isinstance(data.get("export_file"), dict):
            export_meta = dict(data["export_file"])
            export_meta.setdefault("download_url", f"{self.base_url}/api/runs/{run_id}/export")
            artifacts.append(export_meta)

        return {
            "task_id": task_id,
            "run_id": data.get("run_id", run_id),
            "status": str(data.get("status") or "unknown"),
            "result": output_data.get("result"),
            "extracted_data": output_data.get("extracted_data"),
            "artifact_paths": artifacts,
        }


class WebAIMCPGateway:
    """
    Concurrency-bounded, per-task-isolated MCP gateway around WebAI execution.

    Maintains zero shared Playwright browser state and isolates every task's
    status, extracted data, and validated artifact descriptors by ``task_id``.
    """

    def __init__(
        self,
        *,
        max_concurrency: Optional[int] = None,
        runner: Optional[TaskRunnerProtocol] = None,
        artifacts_root: Optional[Union[str, Path]] = None,
    ) -> None:
        self.max_concurrency: int = _resolve_max_concurrency(max_concurrency)
        self._semaphore: asyncio.Semaphore = asyncio.Semaphore(self.max_concurrency)
        self._runner: TaskRunnerProtocol = runner or HttpOrchestratorRunner()
        root_path = Path(artifacts_root) if artifacts_root is not None else _DEFAULT_ARTIFACTS_ROOT
        self._artifacts_root: Path = root_path.expanduser().resolve(strict=False)
        self._tasks: Dict[str, TaskRecord] = {}

    def _task_scope_dir(self, task_id: str) -> Path:
        return (self._artifacts_root / task_id).resolve(strict=False)

    def _filter_artifacts(
        self,
        task_id: str,
        run_id: Optional[Union[int, str]],
        candidates: Optional[Sequence[Any]],
    ) -> List[Dict[str, Any]]:
        scope_dir = self._task_scope_dir(task_id)
        safe: List[Dict[str, Any]] = []
        for item in candidates or ():
            validated = _validate_scoped_artifact_entry(item, scope_dir, run_id)
            if validated is not None:
                safe.append(validated)
        return safe

    async def run_webai_task(
        self,
        task: str,
        url: str = "",
        aria_snapshot_mode: bool = True,
        session_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Validate inputs, enqueue/execute an isolated WebAI task under semaphore cap, and return task metadata."""
        try:
            clean_task = _validate_task(task)
            clean_url = _validate_url(url)
            clean_session_id = _validate_identifier(session_id, "session_id", required=False)
            aria_flag = bool(aria_snapshot_mode)
        except ValueError as val_err:
            return {
                "task_id": None,
                "run_id": None,
                "status": "error",
                "result": None,
                "extracted_data": None,
                "artifact_paths": [],
                "error": str(val_err),
            }

        task_id = f"task_{uuid.uuid4().hex[:12]}"
        record = TaskRecord(
            task_id=task_id,
            task=clean_task,
            url=clean_url,
            aria_snapshot_mode=aria_flag,
            session_id=clean_session_id,
            status="queued",
        )
        self._tasks[task_id] = record

        try:
            async with self._semaphore:
                record.status = "running"
                outcome = await self._runner.submit_task(
                    task_id=task_id,
                    task=clean_task,
                    url=clean_url,
                    aria_snapshot_mode=aria_flag,
                    session_id=clean_session_id,
                )
        except (
            httpx.HTTPError,
            httpx.TimeoutException,
            asyncio.TimeoutError,
            TimeoutError,
            json.JSONDecodeError,
            OSError,
            RuntimeError,
            ValueError,
            TypeError,
        ) as exc:
            err_msg = f"{type(exc).__name__}: {exc}"
            record.status = "error"
            record.error = err_msg
            return {
                "task_id": record.task_id,
                "run_id": record.run_id,
                "status": "error",
                "result": None,
                "extracted_data": None,
                "artifact_paths": [],
                "error": err_msg,
            }

        if not isinstance(outcome, dict):
            err_msg = "Runner returned invalid non-dict response."
            record.status = "error"
            record.error = err_msg
            return {
                "task_id": record.task_id,
                "run_id": record.run_id,
                "status": "error",
                "result": None,
                "extracted_data": None,
                "artifact_paths": [],
                "error": err_msg,
            }

        record.run_id = outcome.get("run_id")
        record.status = str(outcome.get("status") or "completed")
        record.result = outcome.get("result")
        record.extracted_data = outcome.get("extracted_data")
        record.error = str(outcome["error"]) if outcome.get("error") is not None else None
        record.artifact_paths = self._filter_artifacts(
            task_id,
            record.run_id,
            outcome.get("artifact_paths"),
        )

        payload: Dict[str, Any] = {
            "task_id": record.task_id,
            "run_id": record.run_id,
            "status": record.status,
            "result": record.result,
            "extracted_data": record.extracted_data,
            "artifact_paths": list(record.artifact_paths),
        }
        if record.session_id is not None:
            payload["session_id"] = record.session_id
        if record.error is not None:
            payload["error"] = record.error
        return payload

    async def _refresh_record_from_runner(self, record: TaskRecord) -> None:
        """Optionally poll live status from runner when ``fetch_status`` is supported."""
        fetch_fn = getattr(self._runner, "fetch_status", None)
        if not callable(fetch_fn) or record.run_id is None:
            return
        try:
            refreshed = await fetch_fn(task_id=record.task_id, run_id=record.run_id)
        except (
            httpx.HTTPError,
            httpx.TimeoutException,
            asyncio.TimeoutError,
            TimeoutError,
            json.JSONDecodeError,
            OSError,
            RuntimeError,
            ValueError,
        ) as exc:
            record.error = f"{type(exc).__name__}: {exc}"
            return

        if isinstance(refreshed, dict):
            if refreshed.get("status"):
                record.status = str(refreshed["status"])
            if refreshed.get("result") is not None:
                record.result = refreshed.get("result")
            if refreshed.get("extracted_data") is not None:
                record.extracted_data = refreshed.get("extracted_data")
            if refreshed.get("artifact_paths"):
                record.artifact_paths = self._filter_artifacts(
                    record.task_id,
                    record.run_id,
                    refreshed.get("artifact_paths"),
                )

    async def get_task_status(self, task_id: str) -> Dict[str, Any]:
        """Return bounded execution status strictly scoped to the validated ``task_id``."""
        try:
            clean_task_id = _validate_identifier(task_id, "task_id", required=True)
        except ValueError as val_err:
            return {
                "task_id": None,
                "run_id": None,
                "status": "error",
                "summary": "",
                "result": None,
                "error": str(val_err),
            }

        assert clean_task_id is not None
        record = self._tasks.get(clean_task_id)
        if record is None:
            return {
                "task_id": clean_task_id,
                "run_id": None,
                "status": "not_found",
                "summary": "",
                "result": None,
                "error": f"Task '{clean_task_id}' was not found in this gateway.",
            }

        if record.status in ("queued", "running", "started"):
            await self._refresh_record_from_runner(record)

        summary_src = record.result if record.result is not None else record.error
        out: Dict[str, Any] = {
            "task_id": record.task_id,
            "run_id": record.run_id,
            "status": record.status,
            "summary": _bounded_summary(summary_src),
            "result": record.result,
            "extracted_data": record.extracted_data,
        }
        if record.error is not None:
            out["error"] = record.error
        return out

    async def list_task_artifacts(self, task_id: str) -> Dict[str, Any]:
        """Return path-validated export artifact metadata scoped strictly to ``task_id``."""
        try:
            clean_task_id = _validate_identifier(task_id, "task_id", required=True)
        except ValueError as val_err:
            return {
                "task_id": None,
                "run_id": None,
                "status": "error",
                "artifacts": [],
                "error": str(val_err),
            }

        assert clean_task_id is not None
        record = self._tasks.get(clean_task_id)
        if record is None:
            return {
                "task_id": clean_task_id,
                "run_id": None,
                "status": "not_found",
                "artifacts": [],
                "error": f"Task '{clean_task_id}' was not found in this gateway.",
            }

        if record.status in ("queued", "running", "started"):
            await self._refresh_record_from_runner(record)

        safe_artifacts = self._filter_artifacts(record.task_id, record.run_id, record.artifact_paths)
        return {
            "task_id": record.task_id,
            "run_id": record.run_id,
            "status": record.status,
            "artifacts": safe_artifacts,
        }


class FallbackMCPGatewayServer:
    """Lightweight MCP-compatible tool registry and dispatcher used when ``mcp`` SDK is absent."""

    def __init__(
        self,
        gateway: WebAIMCPGateway,
        name: str = "webai-automation-mcp",
        *,
        slim: Optional[bool] = None,
    ) -> None:
        self.gateway = gateway
        self.name = name
        self.slim: bool = resolve_slim_mode(slim)

    def list_tools(self) -> List[Dict[str, Any]]:
        """Return strict JSON schemas for exposed WebAI MCP tools (full or slim 3-tool mode)."""
        if self.slim:
            return _load_slim_tool_manifest()

        descriptions = {
            "run_webai_task": "Submit an isolated WebAI browser automation task with bounded concurrency.",
            "get_task_status": "Retrieve scoped execution status and bounded summary for a single task_id.",
            "list_task_artifacts": "List path-validated export artifacts scoped strictly to a single task_id.",
        }
        return [
            {
                "name": tool_name,
                "description": descriptions[tool_name],
                "inputSchema": TOOL_SCHEMAS[tool_name],
            }
            for tool_name in ("run_webai_task", "get_task_status", "list_task_artifacts")
        ]

    async def call_tool(self, name: str, arguments: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Dispatch an MCP tool call cleanly to the isolated ``WebAIMCPGateway``."""
        args = arguments if isinstance(arguments, dict) else {}
        if self.slim:
            return await _dispatch_slim_tool(self.gateway, name, args)
        if name == "run_webai_task":
            return await self.gateway.run_webai_task(
                task=args.get("task", ""),
                url=args.get("url", ""),
                aria_snapshot_mode=bool(args.get("aria_snapshot_mode", True)),
                session_id=args.get("session_id"),
            )
        if name == "get_task_status":
            return await self.gateway.get_task_status(task_id=args.get("task_id", ""))
        if name == "list_task_artifacts":
            return await self.gateway.list_task_artifacts(task_id=args.get("task_id", ""))
        return {"status": "error", "error": f"Unknown MCP tool: {name!r}"}

    def transport_requirements(self) -> Dict[str, Any]:
        """Report optional SDK status for live stdio / streamable-http / SSE transports."""
        return {
            "mcp_sdk_available": MCP_SDK_AVAILABLE,
            "optional_package": "mcp",
            "install_command": "pip install mcp",
        }

    def run(self, transport: str = "stdio", host: str = "127.0.0.1", port: int = 8090) -> None:
        """Raise a clear dependency hint when attempting live transport without the ``mcp`` SDK."""
        raise ImportError(
            f"Optional 'mcp' SDK package is required to serve live '{transport}' transport "
            f"(host={host}, port={port}). Core gateway logic works in fallback mode; install live SDK with: pip install mcp"
        )


_TRUTHY_SLIM_FLAGS = frozenset({"1", "true", "yes", "on"})


def resolve_slim_mode(slim: Optional[bool] = None) -> bool:
    """Resolve opt-in ``--slim`` mode (default OFF; checks ``WEBAI_MCP_SLIM`` when None)."""
    if slim is False:
        return False
    if slim is True:
        return True
    raw = (os.getenv("WEBAI_MCP_SLIM", "") or "").strip().lower()
    return raw in _TRUTHY_SLIM_FLAGS


def _load_slim_tool_manifest() -> List[Dict[str, Any]]:
    """Load the 3-tool slim MCP manifest from ``webai_playwright.agent_roles``."""
    client_root = str((Path(__file__).resolve().parent / "webai_playwright_python").resolve(strict=False))
    if client_root not in sys.path:
        sys.path.insert(0, client_root)
    from webai_playwright.agent_roles import get_slim_tool_manifest

    return get_slim_tool_manifest()


async def _dispatch_slim_tool(
    gateway: WebAIMCPGateway,
    name: str,
    args: Dict[str, Any],
) -> Dict[str, Any]:
    """Dispatch slim-mode MCP tools (``navigate``, ``act``, ``snapshot``) onto ``WebAIMCPGateway``."""
    if name == "navigate":
        raw_url = args.get("url", "")
        if not isinstance(raw_url, str) or not raw_url.strip():
            return {"status": "error", "error": "navigate requires a non-empty 'url'."}
        wait_until = str(args.get("wait_until", "domcontentloaded") or "domcontentloaded")
        timeout_ms = args.get("timeout_ms", 30000)
        return await gateway.run_webai_task(
            task=f"Navigate to {raw_url.strip()} (wait_until={wait_until}, timeout_ms={timeout_ms})",
            url=raw_url,
            aria_snapshot_mode=True,
        )
    if name == "act":
        action_name = args.get("action", "")
        if not isinstance(action_name, str) or not action_name.strip():
            return {"status": "error", "error": "act requires a non-empty 'action'."}
        payload = {k: v for k, v in args.items() if v is not None}
        return await gateway.run_webai_task(
            task=f"Execute browser action: {json.dumps(payload, ensure_ascii=False, default=str)}",
            aria_snapshot_mode=True,
        )
    if name == "snapshot":
        mode = str(args.get("mode", "aria") or "aria")
        search = args.get("search")
        include_url = bool(args.get("include_url", True))
        task_desc = f"Capture {mode} snapshot (include_url={include_url})"
        if isinstance(search, str) and search.strip():
            task_desc += f" matching '{search.strip()}'"
        return await gateway.run_webai_task(
            task=task_desc,
            aria_snapshot_mode=True,
        )
    return {"status": "error", "error": f"Unknown slim MCP tool: {name!r}"}


def create_mcp_server(
    gateway: Optional[WebAIMCPGateway] = None,
    name: str = "webai-automation-mcp",
    *,
    slim: Optional[bool] = None,
) -> Any:
    """
    Build a FastMCP server bound to an isolated ``WebAIMCPGateway`` when the
    optional ``mcp`` SDK is installed, or a ``FallbackMCPGatewayServer`` otherwise.

    When ``slim=True`` (or ``WEBAI_MCP_SLIM`` is truthy), exposes the 3-tool
    minimal coding-agent surface (``navigate``, ``act``, ``snapshot``) instead
    of the default 3-tool orchestrator wrapper.
    """
    gw = gateway or WebAIMCPGateway()
    is_slim = resolve_slim_mode(slim)
    if MCP_SDK_AVAILABLE:
        from mcp.server.fastmcp import FastMCP  # type: ignore[import-not-found]

        mcp_app = FastMCP(name)

        if is_slim:
            @mcp_app.tool()
            async def navigate(
                url: str,
                wait_until: str = "domcontentloaded",
                timeout_ms: int = 30000,
            ) -> Dict[str, Any]:
                """Navigate the browser to ``url`` cleanly."""
                return await _dispatch_slim_tool(
                    gw,
                    "navigate",
                    {"url": url, "wait_until": wait_until, "timeout_ms": timeout_ms},
                )

            @mcp_app.tool()
            async def act(
                action: str,
                target: Any = None,
                value: Optional[str] = None,
                exact: bool = False,
                min_items: int = 1,
                timeout_ms: int = 15000,
            ) -> Dict[str, Any]:
                """Execute a declarative browser action or assertion primitive."""
                return await _dispatch_slim_tool(
                    gw,
                    "act",
                    {
                        "action": action,
                        "target": target,
                        "value": value,
                        "exact": exact,
                        "min_items": min_items,
                        "timeout_ms": timeout_ms,
                    },
                )

            @mcp_app.tool()
            async def snapshot(
                mode: str = "aria",
                search: Optional[str] = None,
                include_url: bool = True,
            ) -> Dict[str, Any]:
                """Capture a structured accessibility snapshot of the active page."""
                return await _dispatch_slim_tool(
                    gw,
                    "snapshot",
                    {"mode": mode, "search": search, "include_url": include_url},
                )

            return mcp_app

        @mcp_app.tool()
        async def run_webai_task(
            task: str,
            url: str = "",
            aria_snapshot_mode: bool = True,
            session_id: Optional[str] = None,
        ) -> Dict[str, Any]:
            """Submit an isolated WebAI browser automation task."""
            return await gw.run_webai_task(
                task=task,
                url=url,
                aria_snapshot_mode=aria_snapshot_mode,
                session_id=session_id,
            )

        @mcp_app.tool()
        async def get_task_status(task_id: str) -> Dict[str, Any]:
            """Return current execution status and bounded summary for ``task_id``."""
            return await gw.get_task_status(task_id=task_id)

        @mcp_app.tool()
        async def list_task_artifacts(task_id: str) -> Dict[str, Any]:
            """Return path-validated export artifact metadata scoped to ``task_id``."""
            return await gw.list_task_artifacts(task_id=task_id)

        return mcp_app

    return FallbackMCPGatewayServer(gateway=gw, name=name, slim=is_slim)


def main(argv: Optional[Sequence[str]] = None) -> None:
    """CLI entrypoint for launching the WebAI MCP Gateway over stdio, streamable-http, or sse."""
    parser = argparse.ArgumentParser(description="WebAI Multi-User-Safe MCP Gateway")
    parser.add_argument(
        "--transport",
        choices=("stdio", "streamable-http", "sse"),
        default=os.getenv("WEBAI_MCP_TRANSPORT", "stdio"),
        help="MCP transport protocol (default: stdio).",
    )
    parser.add_argument("--host", default=os.getenv("WEBAI_MCP_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("WEBAI_MCP_PORT", "8090")))
    parser.add_argument(
        "--slim",
        action="store_true",
        default=None,
        help="Expose the minimal 3-tool surface (navigate, act, snapshot) for lightweight agents.",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    server = create_mcp_server(slim=(True if args.slim else None))
    if isinstance(server, FallbackMCPGatewayServer):
        server.run(transport=args.transport, host=args.host, port=args.port)
        return

    if hasattr(server, "settings"):
        server.settings.host = args.host
        server.settings.port = args.port
    server.run(transport=args.transport)


if __name__ == "__main__":
    main()
