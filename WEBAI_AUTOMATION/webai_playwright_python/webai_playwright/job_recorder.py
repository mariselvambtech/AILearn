"""
Job recording, screenshot capture, extracted-output persistence, and retention
pruning for Playwright browser runs (local disk + optional GCS mirroring).
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import json
import os
import re
import shutil
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Union
from urllib.parse import urlsplit

VALID_RECORDING_MODES = {"off", "failed_only", "all_jobs", "screenshot_only"}

EXPORT_MIME_TYPES: Dict[str, str] = {
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".csv": "text/csv; charset=utf-8",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain; charset=utf-8",
}

EXCLUDED_EXPORT_NAMES = {
    "generated_task.txt",
    "recorded_steps.json",
    "requirements.txt",
    "plan_cache.json",
}


def normalize_recording_mode(mode: Optional[str]) -> str:
    """Normalize a recording mode string into a supported policy value."""
    cleaned = (mode or "failed_only").strip().lower()
    return cleaned if cleaned in VALID_RECORDING_MODES else "failed_only"


def resolve_recording_config() -> Dict[str, Any]:
    """Read recording policy settings and run identifiers from environment."""
    mode = normalize_recording_mode(os.getenv("WEBAI_RECORDING_MODE", "failed_only"))
    raw_days = os.getenv("WEBAI_RETENTION_DAYS", "7").strip()
    try:
        retention_days = max(1, int(raw_days))
    except ValueError:
        retention_days = 7

    run_id_raw = (os.getenv("WEBAI_RUN_ID") or "").strip()
    run_id: Any = int(run_id_raw) if run_id_raw.isdigit() else (run_id_raw or f"local_{int(time.time())}")

    exec_raw = (os.getenv("WEBAI_EXECUTION_ID") or "").strip()
    execution_id: Optional[int] = int(exec_raw) if exec_raw.isdigit() else None

    return {
        "recording_mode": mode,
        "retention_days": retention_days,
        "run_id": run_id,
        "execution_id": execution_id,
    }


def _sanitize_session_slug(raw_session: str) -> str:
    """Sanitize a session identifier into a safe single directory name."""
    cleaned = "".join(
        ch if (ch.isalnum() or ch in ("-", "_")) else "_"
        for ch in raw_session.strip()
    )
    cleaned = cleaned.strip("._-")
    return cleaned or "default"


def resolve_storage_state_config(
    client_dir: Optional[Path] = None,
    storage_state_path: Optional[Union[str, Path]] = None,
    save_storage_state: Optional[bool] = None,
) -> Dict[str, Any]:
    """
    Resolve opt-in Playwright ``storage_state.json`` load/save settings.

    Disabled by default unless ``storage_state_path`` is provided or one of
    ``WEBAI_STORAGE_STATE_PATH`` / ``WEBAI_STORAGE_STATE_SESSION`` is set.
    Session-based paths are confined strictly under ``<client_dir>/sessions/``.
    """
    base_dir = Path(client_dir) if client_dir else Path.cwd()
    raw_explicit = str(storage_state_path).strip() if storage_state_path is not None else ""
    env_path = (os.getenv("WEBAI_STORAGE_STATE_PATH") or "").strip()
    env_session = (os.getenv("WEBAI_STORAGE_STATE_SESSION") or "").strip()

    resolved_path: Optional[Path] = None
    if raw_explicit:
        resolved_path = Path(raw_explicit)
    elif env_path:
        resolved_path = Path(env_path)
    elif env_session:
        sessions_root = (base_dir / "sessions").resolve()
        slug = _sanitize_session_slug(env_session)
        candidate = (sessions_root / slug / "storage_state.json").resolve()
        if sessions_root in candidate.parents:
            resolved_path = candidate

    if save_storage_state is not None:
        save_enabled = bool(save_storage_state) and resolved_path is not None
    else:
        raw_save = (os.getenv("WEBAI_STORAGE_STATE_SAVE") or "").strip().lower()
        save_enabled = (raw_save in ("1", "true", "yes", "on")) and resolved_path is not None

    return {
        "enabled": resolved_path is not None,
        "save_enabled": save_enabled,
        "path": resolved_path,
    }


def load_valid_storage_state_path(path: Union[str, Path]) -> Optional[Path]:
    """
    Validate that ``path`` points to a readable JSON object ``storage_state.json``.

    Degrades gracefully by logging a warning and returning ``None`` when the file
    is missing, a directory, empty, unreadable, or contains corrupt/non-dict JSON.
    """
    try:
        candidate = Path(path)
        if not candidate.exists() or not candidate.is_file():
            return None
        raw_text = candidate.read_text(encoding="utf-8").strip()
        if not raw_text:
            print(f"[job_recorder] WARN: storage_state file is empty, ignoring: {candidate}")
            return None
        parsed = json.loads(raw_text)
        if not isinstance(parsed, dict):
            print(f"[job_recorder] WARN: storage_state JSON root must be an object, ignoring: {candidate}")
            return None
        return candidate
    except (OSError, json.JSONDecodeError, ValueError, TypeError) as exc:
        print(f"[job_recorder] WARN: invalid storage_state '{path}', starting fresh context: {exc}")
        return None


async def save_context_storage_state(
    context: Any,
    target_path: Union[str, Path],
) -> Optional[Path]:
    """
    Atomically persist Playwright ``context.storage_state`` JSON to ``target_path``.

    Returns the written ``Path`` on success or ``None`` if saving fails.
    """
    if context is None or not hasattr(context, "storage_state"):
        return None

    import tempfile

    dest = Path(target_path)
    tmp_path: Optional[Path] = None
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=str(dest.parent),
            prefix=f".{dest.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)

        state_data = await context.storage_state(path=str(tmp_path))
        if tmp_path.exists() and tmp_path.stat().st_size > 0:
            os.replace(str(tmp_path), str(dest))
            return dest
        if isinstance(state_data, dict):
            tmp_path.write_text(
                json.dumps(state_data, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            os.replace(str(tmp_path), str(dest))
            return dest
        return None
    except (OSError, TypeError, ValueError, RuntimeError) as exc:
        print(f"[job_recorder] WARN: failed to save storage_state to '{dest}': {exc}")
        return None
    finally:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass


async def create_recorded_context(
    browser: Any,
    recording_mode: str = "failed_only",
    client_dir: Optional[Path] = None,
    storage_state_path: Optional[Union[str, Path]] = None,
) -> Any:
    """
    Create a Playwright BrowserContext configured for the active recording policy
    and optional ``storage_state.json`` session restoration.

    Enables 1280x720 WebM recording for ``failed_only`` and ``all_jobs`` modes.
    """
    mode = normalize_recording_mode(recording_mode)
    base_dir = Path(client_dir) if client_dir else Path.cwd()
    context_kwargs: Dict[str, Any] = {}

    if mode in {"failed_only", "all_jobs"}:
        tmp_dir = base_dir / "recordings" / "_tmp"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        context_kwargs["record_video_dir"] = str(tmp_dir)
        context_kwargs["record_video_size"] = {"width": 1280, "height": 720}

    ss_cfg = resolve_storage_state_config(
        client_dir=base_dir,
        storage_state_path=storage_state_path,
    )
    if ss_cfg["enabled"] and ss_cfg["path"] is not None:
        valid_state = load_valid_storage_state_path(ss_cfg["path"])
        if valid_state is not None:
            context_kwargs["storage_state"] = str(valid_state)

    ctx = await browser.new_context(**context_kwargs)
    if mode in {"failed_only", "all_jobs"}:
        tracing_obj = getattr(ctx, "tracing", None)
        if tracing_obj is not None:
            try:
                await tracing_obj.start(screenshots=True, snapshots=True, sources=False)
                setattr(ctx, "_webai_tracing_started", True)
            except Exception as exc:
                print(f"[job_recorder] WARN: failed to start tracing: {exc}")
    return ctx


def collect_and_persist_exports(
    client_dir: Path,
    run_id: Any,
    run_start_ts: float,
    storage_adapter: Optional[Any] = None,
) -> Optional[Dict[str, Any]]:
    """
    Scan ``client_dir``, ``recordings/``, repo root, ``webai_local_server/``, and cwd
    for newly created/modified export files (`.xlsx`, `.csv`, `.docx`, `.txt`)
    created on or after ``run_start_ts - 2.0``.

    Mirrors the latest export artifact to ``recordings/run_{run_id}_export{ext}``
    (and uploads to GCS when ``storage_adapter.backend == "gcs"``), returning
    metadata or ``None`` if no matching export file was created.
    """
    base_dir = Path(client_dir)
    rec_dir = base_dir / "recordings"
    raw_dirs = (
        base_dir,
        rec_dir,
        base_dir.parent,
        base_dir.parent / "webai_local_server",
        Path.cwd(),
    )
    search_dirs: list[Path] = []
    seen_dirs: set[Path] = set()
    for d in raw_dirs:
        try:
            resolved = d.resolve()
        except OSError:
            resolved = d
        if resolved not in seen_dirs:
            seen_dirs.add(resolved)
            search_dirs.append(d)

    candidates = []
    cutoff_ts = float(run_start_ts) - 2.0

    for search_dir in search_dirs:
        if not search_dir.exists():
            continue
        for path in search_dir.iterdir():
            if not path.is_file():
                continue
            name_lower = path.name.lower()
            if name_lower in EXCLUDED_EXPORT_NAMES:
                continue
            if name_lower.startswith("run_") and (
                "_export" in name_lower
                or "_output" in name_lower
                or "_logs" in name_lower
                or "_live" in name_lower
            ):
                continue
            ext = path.suffix.lower()
            if ext not in EXPORT_MIME_TYPES:
                continue
            try:
                mtime = path.stat().st_mtime
                if mtime >= cutoff_ts:
                    candidates.append((mtime, path))
            except OSError:
                continue

    ext_rank = {ext: idx for idx, ext in enumerate(EXPORT_MIME_TYPES.keys())}

    if not candidates:
        for ext, content_type in EXPORT_MIME_TYPES.items():
            rel_key = f"recordings/run_{run_id}_export{ext}"
            direct = base_dir / rel_key
            if direct.exists() and direct.is_file():
                raw_bytes = direct.read_bytes()
                if storage_adapter is not None and getattr(storage_adapter, "backend", "local") == "gcs":
                    try:
                        storage_adapter.save_bytes(rel_key, raw_bytes, content_type=content_type)
                    except Exception as exc:
                        print(f"[job_recorder] WARN: GCS export mirror failed: {exc}")
                return {
                    "filename": direct.name,
                    "rel_path": rel_key,
                    "content_type": content_type,
                    "size_bytes": len(raw_bytes),
                }
        return None

    candidates.sort(key=lambda item: (ext_rank.get(item[1].suffix.lower(), 99), -item[0]))
    _, latest_path = candidates[0]
    ext = latest_path.suffix.lower()
    content_type = EXPORT_MIME_TYPES.get(ext, "application/octet-stream")
    rel_key = f"recordings/run_{run_id}_export{ext}"
    dest_path = base_dir / rel_key
    dest_path.parent.mkdir(parents=True, exist_ok=True)

    raw_bytes = latest_path.read_bytes()
    if latest_path.resolve() != dest_path.resolve():
        dest_path.write_bytes(raw_bytes)

    if storage_adapter is not None and getattr(storage_adapter, "backend", "local") == "gcs":
        try:
            storage_adapter.save_bytes(rel_key, raw_bytes, content_type=content_type)
        except Exception as exc:
            print(f"[job_recorder] WARN: GCS export mirror failed: {exc}")

    return {
        "filename": latest_path.name,
        "rel_path": rel_key,
        "content_type": content_type,
        "size_bytes": len(raw_bytes),
    }


def save_job_output(
    client_dir: Path,
    run_id: Any,
    result: Any,
    extracted_data: Any = None,
    storage_adapter: Optional[Any] = None,
    error_traceback: Optional[str] = None,
    export_file: Optional[Dict[str, Any]] = None,
    telemetry: Optional[Dict[str, Any]] = None,
    page: Optional[Any] = None,
    success: Optional[bool] = None,
) -> Path:
    """
    Persist structured job result, traceback, export metadata, extracted data JSON,
    and (on failed runs) captured Playwright HTTP 4xx/5xx & console/pageerror telemetry.
    """
    base_dir = Path(client_dir)
    rec_dir = base_dir / "recordings"
    rec_dir.mkdir(parents=True, exist_ok=True)
    rel_key = f"recordings/run_{run_id}_output.json"
    out_path = base_dir / rel_key

    resolved_tb = error_traceback
    if not resolved_tb and isinstance(result, dict):
        resolved_tb = result.get("traceback") or result.get("error_traceback")

    if success is not None:
        is_failure = not bool(success)
    elif isinstance(result, dict) and "success" in result:
        is_failure = not bool(result.get("success"))
    else:
        is_failure = bool(resolved_tb)

    payload: Dict[str, Any] = {
        "run_id": run_id,
        "saved_at": datetime.now(timezone.utc).isoformat(),
        "result": result,
        "extracted_data": extracted_data,
        "error_traceback": resolved_tb,
        "export_file": export_file,
    }

    if telemetry is not None:
        payload["telemetry"] = telemetry
        payload["timeline"] = _build_timeline_events(
            telemetry.get("http_errors", []),
            telemetry.get("console_errors", []),
        )
    elif is_failure and page is not None:
        failure_diag = build_failure_telemetry(
            page,
            result=result,
            error_traceback=resolved_tb,
            success=False,
        )
        if failure_diag is not None:
            payload["telemetry"] = failure_diag["telemetry"]
            payload["timeline"] = failure_diag["timeline"]
            counts = failure_diag["telemetry"].get("counts", {})
            http_cnt = counts.get("http_error_count", 0)
            console_cnt = counts.get("console_error_count", 0)
            if http_cnt or console_cnt:
                print(
                    f"[job_recorder] TELEMETRY failure diagnostics: "
                    f"http_errors={http_cnt}, console_errors={console_cnt}",
                    flush=True,
                )

    out_path.write_text(json.dumps(payload, indent=2, default=str, ensure_ascii=False), encoding="utf-8")

    if storage_adapter is not None and getattr(storage_adapter, "backend", "local") == "gcs":
        try:
            storage_adapter.save_json(rel_key, payload)
        except Exception as exc:
            print(f"[job_recorder] WARN: GCS output mirror failed: {exc}")

    return out_path


def prune_expired_recordings(
    client_dir: Path,
    retention_days: int = 7,
    storage_adapter: Optional[Any] = None,
) -> int:
    """
    Delete local and GCS job recordings older than ``retention_days``.

    Returns the count of deleted local and remote artifacts.
    """
    if retention_days <= 0:
        return 0

    cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
    removed = 0
    rec_dir = Path(client_dir) / "recordings"

    if rec_dir.exists():
        for item in rec_dir.iterdir():
            if not item.is_file():
                continue
            try:
                mtime = datetime.fromtimestamp(item.stat().st_mtime, tz=timezone.utc)
                if mtime < cutoff:
                    item.unlink(missing_ok=True)
                    removed += 1
            except OSError:
                pass

    if storage_adapter is not None and getattr(storage_adapter, "backend", "local") == "gcs":
        try:
            objects = storage_adapter.list_objects_with_mtime("recordings/")
            for rel_key, mtime in objects:
                if mtime.tzinfo is None:
                    mtime = mtime.replace(tzinfo=timezone.utc)
                if mtime < cutoff:
                    if storage_adapter.delete_file(rel_key):
                        removed += 1
        except Exception as exc:
            print(f"[job_recorder] WARN: GCS retention pruning failed: {exc}")

    return removed


async def finalize_job_recording(
    context: Any,
    page: Any,
    recording_mode: str,
    run_id: Any,
    execution_id: Optional[int],
    success: bool,
    storage_adapter: Optional[Any] = None,
    client_dir: Optional[Path] = None,
    retention_days: int = 7,
    storage_state_path: Optional[Union[str, Path]] = None,
    save_storage_state: Optional[bool] = None,
    attached_browser: bool = False,
) -> Optional[Path]:
    """
    Finalize Playwright video, failure screenshot, and optional session ``storage_state``.

    - In ``failed_only``: deletes the temporary `.webm` if ``success`` is True,
      otherwise saves ``recordings/run_{run_id}.webm`` and mirrors to GCS.
    - In ``all_jobs``: always saves ``recordings/run_{run_id}.webm`` and mirrors to GCS.
    - In ``screenshot_only``: captures ``recordings/run_{run_id}.png`` when ``success`` is False.
    - When ``success`` is True and storage-state saving is opted in, persists ``storage_state.json``
      before closing ``context``.
    - When ``attached_browser`` is True (live CDP attach), the context is never closed,
      failure screenshots and storage-state capture are skipped, and the attached
      browser is left running (see ``browser_attach``).
    - Prunes recordings older than ``retention_days``.
    """
    mode = normalize_recording_mode(recording_mode)
    base_dir = Path(client_dir) if client_dir else Path.cwd()
    rec_dir = base_dir / "recordings"
    rec_dir.mkdir(parents=True, exist_ok=True)
    saved_artifact: Optional[Path] = None

    try:
        # Capture failure diagnostic screenshot before closing the context.
        # Attached (live CDP) browsers are never screenshotted for privacy.
        if not success and mode != "off" and page is not None and not attached_browser:
            png_rel = f"recordings/run_{run_id}.png"
            png_path = base_dir / png_rel
            try:
                await page.screenshot(path=str(png_path), full_page=True)
                saved_artifact = png_path
                if storage_adapter is not None and getattr(storage_adapter, "backend", "local") == "gcs":
                    storage_adapter.save_bytes(png_rel, png_path.read_bytes(), content_type="image/png")
            except Exception as exc:
                print(f"[job_recorder] WARN: screenshot capture failed: {exc}")

        video_obj = getattr(page, "video", None) if page is not None else None

        if success and context is not None and not attached_browser:
            ss_cfg = resolve_storage_state_config(
                client_dir=base_dir,
                storage_state_path=storage_state_path,
                save_storage_state=save_storage_state,
            )
            if ss_cfg["save_enabled"] and ss_cfg["path"] is not None:
                await save_context_storage_state(context, ss_cfg["path"])

        if context is not None:
            tracing_obj = getattr(context, "tracing", None)
            if (
                mode in {"failed_only", "all_jobs"}
                and tracing_obj is not None
                and getattr(context, "_webai_tracing_started", False) is True
            ):
                should_save_trace = mode == "all_jobs" or not success
                try:
                    if should_save_trace:
                        trace_rel = f"recordings/run_{run_id}_trace.zip"
                        trace_path = base_dir / trace_rel
                        trace_path.parent.mkdir(parents=True, exist_ok=True)
                        await tracing_obj.stop(path=str(trace_path))
                        if saved_artifact is None and trace_path.exists():
                            saved_artifact = trace_path
                        if (
                            storage_adapter is not None
                            and getattr(storage_adapter, "backend", "local") == "gcs"
                            and trace_path.exists()
                        ):
                            storage_adapter.save_bytes(
                                trace_rel,
                                trace_path.read_bytes(),
                                content_type="application/zip",
                            )
                    else:
                        await tracing_obj.stop()
                except Exception as exc:
                    print(f"[job_recorder] WARN: trace stop failed: {exc}")

        # Never close a live, user-owned attached browser context (see browser_attach).
        if context is not None and not attached_browser:
            await context.close()
        detach_page_telemetry(page)

        if mode in {"failed_only", "all_jobs"} and video_obj is not None:
            raw_video_path = await video_obj.path()
            src_path = Path(raw_video_path) if raw_video_path else None
            if src_path and src_path.exists():
                if mode == "failed_only" and success:
                    src_path.unlink(missing_ok=True)
                else:
                    webm_rel = f"recordings/run_{run_id}.webm"
                    dest_path = base_dir / webm_rel
                    dest_path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(src_path), str(dest_path))
                    saved_artifact = dest_path
                    if storage_adapter is not None and getattr(storage_adapter, "backend", "local") == "gcs":
                        storage_adapter.save_bytes(
                            webm_rel,
                            dest_path.read_bytes(),
                            content_type="video/webm",
                        )
    except Exception as exc:
        print(f"[job_recorder] WARN: recording finalization error (exec={execution_id}): {exc}")
    finally:
        detach_page_telemetry(page)
        prune_expired_recordings(
            base_dir,
            retention_days=retention_days,
            storage_adapter=storage_adapter,
        )

    return saved_artifact


# ---------------------------------------------------------------------------
# Page Failure Telemetry & Timeline Diagnostics
# ---------------------------------------------------------------------------

MAX_TELEMETRY_HTTP_ERRORS: int = 50
MAX_TELEMETRY_CONSOLE_ERRORS: int = 50
MAX_TELEMETRY_NETWORK_REQUESTS: int = 100
MAX_TELEMETRY_TIMELINE_EVENTS: int = 100
MAX_TELEMETRY_URL_CHARS: int = 300
MAX_TELEMETRY_MSG_CHARS: int = 500

_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9\-._~+/]+=*")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_SECRET_KV_RE = re.compile(
    r"(?i)\b(token|password|passwd|secret|api_key|apikey|access_token|refresh_token|session_id|authorization)\b(\s*[=:]\s*)([^\s,;\"'&]+)"
)
_INLINE_QUERY_RE = re.compile(r"(https?://[^\s?#]+)\?[^\s#]*(#[^\s]*)?")


def _truncate_text(text: str, max_len: int) -> str:
    """Truncate ``text`` to at most ``max_len`` characters with an ellipsis."""
    if max_len <= 0:
        return ""
    if len(text) <= max_len:
        return text
    if max_len <= 3:
        return text[:max_len]
    return text[: max_len - 3] + "..."


def _sanitize_telemetry_url(raw_url: Any, max_len: int = MAX_TELEMETRY_URL_CHARS) -> str:
    """Strip credentials, query parameters, and fragments from a URL and truncate safely."""
    text = str(raw_url or "").strip()
    if not text:
        return ""
    if text.lower().startswith("data:"):
        return "data:[redacted]"
    try:
        parts = urlsplit(text)
        if parts.scheme and parts.hostname:
            host = parts.hostname
            if parts.port is not None:
                host = f"{host}:{parts.port}"
            cleaned = f"{parts.scheme}://{host}{parts.path or ''}"
        else:
            cleaned = parts.path or text.split("?", 1)[0].split("#", 1)[0]
    except ValueError:
        cleaned = text.split("?", 1)[0].split("#", 1)[0]
    return _truncate_text(cleaned, max_len)


def _sanitize_telemetry_message(raw_text: Any, max_len: int = MAX_TELEMETRY_MSG_CHARS) -> str:
    """Collapse whitespace, redact common PII/secret patterns, and truncate safely."""
    text = re.sub(r"\s+", " ", str(raw_text or "")).strip()
    if not text:
        return ""
    text = _INLINE_QUERY_RE.sub(r"\1", text)
    text = _BEARER_RE.sub("Bearer [REDACTED]", text)
    text = _EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    text = _SECRET_KV_RE.sub(r"\1\2[REDACTED]", text)
    return _truncate_text(text, max_len)


MAX_DETAIL_BODY_CHARS: int = 64 * 1024

_SENSITIVE_HEADER_NAMES: "frozenset[str]" = frozenset(
    {
        "authorization",
        "proxy-authorization",
        "cookie",
        "set-cookie",
        "x-api-key",
        "api-key",
        "apikey",
        "x-auth-token",
        "authentication",
    }
)

_JSON_SECRET_STRING_RE: "re.Pattern[str]" = re.compile(
    r'(?i)(")(token|password|passwd|secret|api_key|apikey|access_token|refresh_token|session_id|authorization)(")\s*:\s*"[^"]*"'
)


def _redact_detail_headers(raw_headers: Any) -> Dict[str, str]:
    """Redact values of sensitive headers while preserving every other entry."""
    if not isinstance(raw_headers, dict):
        return {}
    redacted: Dict[str, str] = {}
    for key, value in raw_headers.items():
        name = str(key)
        if name.strip().lower() in _SENSITIVE_HEADER_NAMES:
            redacted[name] = "[REDACTED]"
        else:
            redacted[name] = _truncate_text(str(value), MAX_TELEMETRY_MSG_CHARS)
    return redacted


def _redact_detail_text(raw_text: Any, max_len: int = MAX_DETAIL_BODY_CHARS) -> str:
    """Redact bearer/secret patterns (including JSON string values) without collapsing whitespace."""
    text = str(raw_text or "")
    if not text:
        return ""
    text = _BEARER_RE.sub("Bearer [REDACTED]", text)
    text = _SECRET_KV_RE.sub(r"\1\2[REDACTED]", text)
    text = _JSON_SECRET_STRING_RE.sub(r'\1\2\3: "[REDACTED]"', text)
    return _truncate_text(text, max_len)


def _build_timeline_events(
    http_errors: Any,
    console_errors: Any,
) -> list[Dict[str, Any]]:
    """Build a bounded, chronologically sorted list of error timeline events."""
    events: list[Dict[str, Any]] = []
    if isinstance(http_errors, (list, deque)):
        for item in http_errors:
            if not isinstance(item, dict):
                continue
            status = item.get("status")
            method = item.get("method") or "HTTP"
            url = item.get("url") or ""
            events.append({
                "offset_sec": float(item.get("offset_sec") or 0.0),
                "timestamp": item.get("timestamp") or "",
                "kind": "http_error",
                "level": "ERROR",
                "status": status,
                "url": url,
                "summary": _truncate_text(f"HTTP {status} {method} {url}".strip(), MAX_TELEMETRY_MSG_CHARS),
            })

    if isinstance(console_errors, (list, deque)):
        for item in console_errors:
            if not isinstance(item, dict):
                continue
            source = str(item.get("source") or "console")
            msg = str(item.get("message") or "")
            ev: Dict[str, Any] = {
                "offset_sec": float(item.get("offset_sec") or 0.0),
                "timestamp": item.get("timestamp") or "",
                "kind": "pageerror" if source == "pageerror" else "console_error",
                "level": "ERROR",
                "summary": _truncate_text(msg, MAX_TELEMETRY_MSG_CHARS),
            }
            if item.get("url"):
                ev["url"] = item["url"]
            events.append(ev)

    events.sort(key=lambda ev: (ev["offset_sec"], ev["timestamp"]))
    if len(events) > MAX_TELEMETRY_TIMELINE_EVENTS:
        events = events[-MAX_TELEMETRY_TIMELINE_EVENTS:]
    return events


@dataclass
class PageTelemetryCollector:
    """Bounded per-page collector for Playwright network requests, HTTP 4xx/5xx, console error, and pageerror events."""

    run_start_ts: float = field(default_factory=time.time)
    http_errors: deque[Dict[str, Any]] = field(
        default_factory=lambda: deque(maxlen=MAX_TELEMETRY_HTTP_ERRORS)
    )
    console_errors: deque[Dict[str, Any]] = field(
        default_factory=lambda: deque(maxlen=MAX_TELEMETRY_CONSOLE_ERRORS)
    )
    network_requests: deque[Dict[str, Any]] = field(
        default_factory=lambda: deque(maxlen=MAX_TELEMETRY_NETWORK_REQUESTS)
    )
    dropped_http_errors: int = 0
    dropped_console_errors: int = 0
    dropped_network_requests: int = 0
    private_task: bool = False
    _detailed_responses: deque[Any] = field(
        default_factory=lambda: deque(maxlen=MAX_TELEMETRY_NETWORK_REQUESTS),
        repr=False,
    )
    _listeners: Dict[str, Any] = field(default_factory=dict, repr=False)

    def _offset_and_ts(self) -> tuple[float, str]:
        now = time.time()
        offset = round(max(0.0, now - self.run_start_ts), 3)
        ts = datetime.fromtimestamp(now, tz=timezone.utc).isoformat()
        return offset, ts

    @staticmethod
    def _parse_positive_int(limit: Any) -> Optional[int]:
        """Validate a strictly positive integer parameter, rejecting bool/float/invalid values."""
        if isinstance(limit, (bool, float)):
            return None
        try:
            resolved = int(limit)
        except (TypeError, ValueError):
            return None
        return resolved if resolved > 0 else None

    def record_response(self, response: Any) -> None:
        """Capture bounded network request metadata (all statuses), HTTP 4xx/5xx errors, and
        the raw Response for on-demand detail inspection unless the run is private."""
        try:
            status = getattr(response, "status", None)
            if callable(status):
                status = status()
            if isinstance(status, bool) or not isinstance(status, int):
                return

            req = getattr(response, "request", None)
            method = getattr(req, "method", None) if req is not None else None
            if callable(method):
                method = method()
            resource_type = getattr(req, "resource_type", None) if req is not None else None
            if callable(resource_type):
                resource_type = resource_type()

            raw_url = getattr(response, "url", "")
            if callable(raw_url):
                raw_url = raw_url()

            offset, ts = self._offset_and_ts()
            clean_method = str(method or "").upper()[:16]
            clean_resource_type = str(resource_type or "")[:32]
            clean_url = _sanitize_telemetry_url(raw_url)

            if self.network_requests.maxlen is not None and len(self.network_requests) >= self.network_requests.maxlen:
                self.dropped_network_requests += 1
            self.network_requests.append({
                "timestamp": ts,
                "offset_sec": offset,
                "status": status,
                "method": clean_method,
                "resource_type": clean_resource_type,
                "url": clean_url,
            })

            # Decision 45 privacy contract: private/auth-marked runs never retain
            # raw response objects, so full-body/header inspection is impossible.
            if not self.private_task:
                self._detailed_responses.append(response)

            if status < 400:
                return

            raw_status_text = getattr(response, "status_text", "")
            if callable(raw_status_text):
                raw_status_text = raw_status_text()

            if self.http_errors.maxlen is not None and len(self.http_errors) >= self.http_errors.maxlen:
                self.dropped_http_errors += 1
            self.http_errors.append({
                "timestamp": ts,
                "offset_sec": offset,
                "status": status,
                "status_text": _sanitize_telemetry_message(raw_status_text, max_len=120),
                "method": clean_method,
                "resource_type": clean_resource_type,
                "url": clean_url,
            })
        except (AttributeError, TypeError, ValueError, RuntimeError) as exc:
            print(f"[job_recorder] WARN: response telemetry capture failed: {exc}")

    def record_console(self, msg: Any) -> None:
        """Capture Playwright console error events with PII-safe message sanitization."""
        try:
            msg_type = getattr(msg, "type", "")
            if callable(msg_type):
                msg_type = msg_type()
            if str(msg_type or "").strip().lower() != "error":
                return

            raw_text = getattr(msg, "text", "")
            if callable(raw_text):
                raw_text = raw_text()

            loc = getattr(msg, "location", None)
            if callable(loc):
                loc = loc()
            loc_url = ""
            loc_line: Optional[int] = None
            if isinstance(loc, dict):
                loc_url = _sanitize_telemetry_url(loc.get("url"))
                raw_line = loc.get("lineNumber")
                if isinstance(raw_line, int):
                    loc_line = raw_line

            offset, ts = self._offset_and_ts()
            if self.console_errors.maxlen is not None and len(self.console_errors) >= self.console_errors.maxlen:
                self.dropped_console_errors += 1
            entry: Dict[str, Any] = {
                "timestamp": ts,
                "offset_sec": offset,
                "source": "console",
                "level": "error",
                "message": _sanitize_telemetry_message(raw_text),
                "url": loc_url,
            }
            if loc_line is not None:
                entry["line"] = loc_line
            self.console_errors.append(entry)
        except (AttributeError, TypeError, ValueError, RuntimeError) as exc:
            print(f"[job_recorder] WARN: console telemetry capture failed: {exc}")

    def record_pageerror(self, err: Any) -> None:
        """Capture uncaught browser pageerror exceptions with PII-safe sanitization."""
        try:
            offset, ts = self._offset_and_ts()
            if self.console_errors.maxlen is not None and len(self.console_errors) >= self.console_errors.maxlen:
                self.dropped_console_errors += 1
            self.console_errors.append({
                "timestamp": ts,
                "offset_sec": offset,
                "source": "pageerror",
                "level": "error",
                "message": _sanitize_telemetry_message(err),
                "url": "",
            })
        except (AttributeError, TypeError, ValueError, RuntimeError) as exc:
            print(f"[job_recorder] WARN: pageerror telemetry capture failed: {exc}")

    def to_payload(self) -> Dict[str, Any]:
        """Serialize collected error buffers and chronological timeline events."""
        http_list = list(self.http_errors)
        console_list = list(self.console_errors)
        return {
            "telemetry": {
                "http_errors": http_list,
                "console_errors": console_list,
                "counts": {
                    "http_error_count": len(http_list),
                    "console_error_count": len(console_list),
                    "dropped_http_errors": self.dropped_http_errors,
                    "dropped_console_errors": self.dropped_console_errors,
                },
            },
            "timeline": _build_timeline_events(http_list, console_list),
        }

    def recent_snapshot(self, limit: int = 25) -> Dict[str, Any]:
        """
        Return a read-only, non-mutating slice of the most recent HTTP and console/pageerror
        telemetry entries along with current buffer counts.

        Returns an empty dict if ``limit`` is not a positive integer.
        """
        resolved_limit = self._parse_positive_int(limit)
        if resolved_limit is None:
            return {}

        http_all = list(self.http_errors)
        console_all = list(self.console_errors)
        return {
            "http_errors": [dict(item) for item in http_all[-resolved_limit:]],
            "console_errors": [dict(item) for item in console_all[-resolved_limit:]],
            "counts": {
                "http_error_count": len(http_all),
                "console_error_count": len(console_all),
                "dropped_http_errors": self.dropped_http_errors,
                "dropped_console_errors": self.dropped_console_errors,
            },
        }

    def recent_network_requests(
        self,
        limit: int = 50,
        status_min: Optional[int] = None,
        url_contains: Optional[str] = None,
        filter_regex: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Return a read-only, non-mutating slice of sanitized HTTP response metadata
        (including 2xx/3xx), optionally filtered by ``status_min``, ``url_contains``,
        and a ``filter_regex`` regular expression matched against the sanitized URL.

        Returns ``{}`` when any argument is invalid (including malformed ``filter_regex``).
        """
        resolved_limit = self._parse_positive_int(limit)
        if resolved_limit is None:
            return {}

        resolved_status_min: Optional[int] = None
        if status_min is not None:
            if isinstance(status_min, (bool, float)):
                return {}
            try:
                resolved_status_min = int(status_min)
            except (TypeError, ValueError):
                return {}

        needle = ""
        if url_contains is not None:
            if not isinstance(url_contains, str):
                return {}
            needle = url_contains.strip().lower()

        compiled: Optional["re.Pattern[str]"] = None
        if filter_regex is not None:
            if not isinstance(filter_regex, str):
                return {}
            try:
                compiled = re.compile(filter_regex)
            except re.error:
                return {}

        all_entries = list(self.network_requests)
        matched: list[Dict[str, Any]] = []
        for entry in all_entries:
            entry_url = str(entry.get("url") or "")
            if resolved_status_min is not None and entry.get("status", 0) < resolved_status_min:
                continue
            if needle and needle not in entry_url.lower():
                continue
            if compiled is not None and not compiled.search(entry_url):
                continue
            matched.append(entry)

        sliced = matched[-resolved_limit:]
        return {
            "network_requests": [dict(item) for item in sliced],
            "counts": {
                "total_count": len(all_entries),
                "matched_count": len(matched),
                "returned_count": len(sliced),
                "dropped_network_requests": self.dropped_network_requests,
            },
        }

    async def get_request_details(
        self,
        index: Any,
        part: Optional[str] = None,
        filename: Optional[str] = None,
        allowed_roots: Optional[list[Any]] = None,
    ) -> Dict[str, Any]:
        """
        Return ``browser_network_request``-style details for the retained response at
        1-based chronological ``index`` (headers redacted, bodies capped and redacted).

        Fails closed (``{"ok": False, "privacy_blocked": True}``) when this collector is
        marked private per the Decision 45 contract — raw bodies/headers are never
        retained, returned, or written to ``filename`` for private/auth-marked runs.
        ``part`` selects a single field; ``filename`` writes the full view under
        containment-enforced ``allowed_roots`` (default: current working directory).
        """
        resolved_index = self._parse_positive_int(index)
        if resolved_index is None:
            return {"ok": False, "error": "index must be a positive integer (1-based)."}
        if self.private_task:
            return {
                "ok": False,
                "privacy_blocked": True,
                "error": (
                    "Raw request details are disabled for private/auth-marked runs "
                    "(Decision 45); no bodies or headers were retained."
                ),
            }
        retained: list[Any] = list(self._detailed_responses)
        if resolved_index > len(retained):
            return {
                "ok": False,
                "error": f"index {resolved_index} out of range; {len(retained)} responses retained.",
            }

        request_view = await self._build_detail_view(retained[resolved_index - 1])

        if part is not None:
            if part not in request_view:
                return {
                    "ok": False,
                    "error": f"unknown part '{part}'; expected one of {sorted(request_view)}.",
                }
            return {
                "ok": True,
                "index": resolved_index,
                "part": part,
                "value": request_view[part],
                "retained": len(retained),
            }

        if filename is not None:
            target = self._resolve_detail_target(filename, allowed_roots)
            if isinstance(target, str):
                return {"ok": False, "error": target}
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(
                    json.dumps(
                        {"ok": True, "index": resolved_index, "request": request_view},
                        ensure_ascii=False,
                        indent=2,
                    ),
                    encoding="utf-8",
                )
            except (OSError, TypeError, ValueError) as exc:
                return {"ok": False, "error": f"failed to write detail file: {exc}"}
            return {
                "ok": True,
                "index": resolved_index,
                "saved_path": str(target),
                "retained": len(retained),
            }

        return {
            "ok": True,
            "index": resolved_index,
            "retained": len(retained),
            "request": request_view,
        }

    @staticmethod
    def _resolve_detail_target(filename: Any, allowed_roots: Optional[list[Any]]) -> Union[Path, str]:
        """Resolve a detail-export ``filename`` under containment roots. Returns a Path or error."""
        if not isinstance(filename, str) or not filename.strip():
            return "filename must be a non-empty string."
        if "\x00" in filename:
            return "filename contains a null byte."

        roots: list[Path] = []
        for root in (allowed_roots or [Path.cwd()]):
            if isinstance(root, (str, Path)):
                roots.append(Path(root).resolve())

        candidate = Path(filename.strip())
        base = roots[0] if roots else Path.cwd().resolve()
        resolved = candidate if candidate.is_absolute() else (base / candidate)
        resolved = resolved.resolve()

        if not any(resolved == root or root in resolved.parents for root in roots):
            return f"filename '{filename}' escapes the allowed roots."
        return resolved

    @staticmethod
    def _redact_post_data(post_data: Any) -> str:
        """Redact and cap request post data, preserving ``[binary N bytes]`` placeholders."""
        if post_data is None:
            return ""
        if isinstance(post_data, (bytes, bytearray)):
            try:
                return _redact_detail_text(bytes(post_data).decode("utf-8"))
            except UnicodeDecodeError:
                return f"[binary {len(post_data)} bytes]"
        return _redact_detail_text(post_data)

    async def _extract_detail_body(self, response: Any) -> str:
        """Return the redacted, capped body text; degrade to ``[binary N bytes]`` when undecodable."""
        text_fn = getattr(response, "text", None)
        if callable(text_fn):
            try:
                return _redact_detail_text(await text_fn())
            except (AttributeError, TypeError, ValueError, RuntimeError, OSError) as exc:
                print(f"[job_recorder] WARN: response.text() unavailable, falling back to body(): {exc}")
        body_fn = getattr(response, "body", None)
        if callable(body_fn):
            try:
                raw_bytes = await body_fn()
                if isinstance(raw_bytes, (bytes, bytearray)):
                    try:
                        return _redact_detail_text(bytes(raw_bytes).decode("utf-8"))
                    except UnicodeDecodeError:
                        return f"[binary {len(raw_bytes)} bytes]"
                return _redact_detail_text(raw_bytes)
            except (AttributeError, TypeError, ValueError, RuntimeError, OSError) as exc:
                print(f"[job_recorder] WARN: response body capture failed: {exc}")
        return "[unavailable]"

    async def _build_detail_view(self, response: Any) -> Dict[str, Any]:
        """Build the redacted, bounded detail view (url/status/headers/post_data/body) for a raw Response."""
        status = getattr(response, "status", None)
        if callable(status):
            status = status()
        raw_url = getattr(response, "url", "")
        if callable(raw_url):
            raw_url = raw_url()
        status_text = getattr(response, "status_text", "")
        if callable(status_text):
            status_text = status_text()
        req = getattr(response, "request", None)
        method = getattr(req, "method", None) if req is not None else None
        if callable(method):
            method = method()
        resource_type = getattr(req, "resource_type", None) if req is not None else None
        if callable(resource_type):
            resource_type = resource_type()
        req_headers = getattr(req, "headers", None) if req is not None else None
        if callable(req_headers):
            req_headers = req_headers()
        resp_headers = getattr(response, "headers", None)
        if callable(resp_headers):
            resp_headers = resp_headers()
        post_data = getattr(req, "post_data", None) if req is not None else None
        if callable(post_data):
            post_data = post_data()

        view: Dict[str, Any] = {
            "url": _sanitize_telemetry_url(raw_url),
            "status": status,
            "status_text": _sanitize_telemetry_message(status_text, max_len=120),
            "method": str(method or "").upper()[:16],
            "resource_type": str(resource_type or "")[:32],
            "request_headers": _redact_detail_headers(req_headers),
            "response_headers": _redact_detail_headers(resp_headers),
            "post_data": self._redact_post_data(post_data),
        }
        view["body"] = await self._extract_detail_body(response)
        return view


def attach_page_telemetry(
    page: Any,
    run_start_ts: Optional[float] = None,
    private_task: bool = False,
) -> Optional[PageTelemetryCollector]:
    """
    Idempotently attach Playwright ``response``, ``console``, and ``pageerror``
    failure telemetry listeners to ``page``.

    When ``private_task`` is True (Decision 45), the collector never retains raw
    response objects, so on-demand request detail inspection fails closed.

    Returns the attached ``PageTelemetryCollector`` or ``None`` if ``page`` does not
    expose ``on(...)``. Never raises into the browser automation flow.
    """
    if page is None:
        return None
    existing = getattr(page, "_webai_telemetry", None)
    if isinstance(existing, PageTelemetryCollector):
        return existing

    on_fn = getattr(page, "on", None)
    if not callable(on_fn):
        return None

    collector = PageTelemetryCollector(
        run_start_ts=float(run_start_ts) if run_start_ts is not None else time.time(),
        private_task=bool(private_task),
    )
    listeners = {
        "response": collector.record_response,
        "console": collector.record_console,
        "pageerror": collector.record_pageerror,
    }
    try:
        for event_name, callback in listeners.items():
            on_fn(event_name, callback)
            collector._listeners[event_name] = callback
        setattr(page, "_webai_telemetry", collector)
    except (AttributeError, TypeError, ValueError, RuntimeError) as exc:
        print(f"[job_recorder] WARN: failed to attach page telemetry: {exc}")
        return None
    return collector


def detach_page_telemetry(page: Any) -> None:
    """Safely remove attached telemetry listeners from ``page`` without raising."""
    if page is None:
        return
    collector = getattr(page, "_webai_telemetry", None)
    if not isinstance(collector, PageTelemetryCollector):
        return
    remove_fn = getattr(page, "remove_listener", None)
    if not callable(remove_fn) or not collector._listeners:
        return
    for event_name, callback in list(collector._listeners.items()):
        try:
            remove_fn(event_name, callback)
        except (AttributeError, TypeError, ValueError, RuntimeError):
            pass
    collector._listeners.clear()


def build_failure_telemetry(
    page: Optional[Any],
    result: Any = None,
    error_traceback: Optional[str] = None,
    success: Optional[bool] = None,
) -> Optional[Dict[str, Any]]:
    """
    Return serialized failure telemetry and timeline events when the run failed
    and ``page`` has an attached ``PageTelemetryCollector``; otherwise ``None``.
    """
    if success is not None:
        is_failure = not bool(success)
    elif isinstance(result, dict) and "success" in result:
        is_failure = not bool(result.get("success"))
    else:
        is_failure = bool(error_traceback)

    if not is_failure or page is None:
        return None

    collector = getattr(page, "_webai_telemetry", None)
    if not isinstance(collector, PageTelemetryCollector):
        return None
    return collector.to_payload()


def get_recent_telemetry(page: Any, limit: int = 25) -> Dict[str, Any]:
    """
    Read-only mid-run inspection helper returning recent ``http_errors``,
    ``console_errors``, and ``counts`` from ``page`` without mutating or
    clearing the attached ``PageTelemetryCollector`` buffers.

    Returns ``{}`` gracefully when ``page`` is ``None``, lacks an attached
    ``PageTelemetryCollector``, or ``limit`` is invalid (non-integer or ``<= 0``).
    """
    if page is None or isinstance(limit, (bool, float)):
        return {}
    try:
        resolved_limit = int(limit)
    except (TypeError, ValueError):
        return {}
    if resolved_limit <= 0:
        return {}

    try:
        collector = getattr(page, "_webai_telemetry", None)
        if not isinstance(collector, PageTelemetryCollector):
            return {}
        return collector.recent_snapshot(limit=resolved_limit)
    except (AttributeError, TypeError, ValueError, RuntimeError):
        return {}


def get_network_requests(
    page: Any,
    limit: int = 50,
    status_min: Optional[int] = None,
    url_contains: Optional[str] = None,
    filter_regex: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Read-only mid-run inspection helper returning bounded, sanitized network
    request metadata (2xx/3xx/4xx/5xx) from ``page`` without mutating buffers.

    ``filter_regex`` (Playwright MCP ``browser_network_requests`` parity) narrows
    results by regular expression against the sanitized URL.

    Returns ``{}`` gracefully when ``page`` is ``None``, lacks an attached
    ``PageTelemetryCollector``, or filter/limit arguments are invalid.
    """
    if page is None:
        return {}
    try:
        collector = getattr(page, "_webai_telemetry", None)
        if not isinstance(collector, PageTelemetryCollector):
            return {}
        return collector.recent_network_requests(
            limit=limit,
            status_min=status_min,
            url_contains=url_contains,
            filter_regex=filter_regex,
        )
    except (AttributeError, TypeError, ValueError, RuntimeError):
        return {}


async def get_network_request_details(
    page: Any,
    index: Any,
    part: Optional[str] = None,
    filename: Optional[str] = None,
    allowed_roots: Optional[list[Any]] = None,
) -> Dict[str, Any]:
    """
    Read-only mid-run inspection helper (Playwright MCP ``browser_network_request`` parity)
    returning the redacted detail view for the retained response at 1-based ``index``.

    Fails closed with ``privacy_blocked`` for private/auth-marked runs (Decision 45).
    Returns ``{}`` gracefully when ``page`` is ``None`` or lacks an attached collector.
    """
    if page is None:
        return {}
    try:
        collector = getattr(page, "_webai_telemetry", None)
        if not isinstance(collector, PageTelemetryCollector):
            return {}
        return await collector.get_request_details(
            index,
            part=part,
            filename=filename,
            allowed_roots=allowed_roots,
        )
    except (AttributeError, TypeError, ValueError, RuntimeError):
        return {}
