"""
Job recording, screenshot capture, extracted-output persistence, and retention
pruning for Playwright browser runs (local disk + optional GCS mirroring).
"""
from __future__ import annotations

import json
import os
import shutil
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional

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


async def create_recorded_context(
    browser: Any,
    recording_mode: str = "failed_only",
    client_dir: Optional[Path] = None,
) -> Any:
    """
    Create a Playwright BrowserContext configured for the active recording policy.

    Enables 1280x720 WebM recording for ``failed_only`` and ``all_jobs`` modes.
    """
    mode = normalize_recording_mode(recording_mode)
    if mode in {"failed_only", "all_jobs"}:
        base_dir = Path(client_dir) if client_dir else Path.cwd()
        tmp_dir = base_dir / "recordings" / "_tmp"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        return await browser.new_context(
            record_video_dir=str(tmp_dir),
            record_video_size={"width": 1280, "height": 720},
        )
    return await browser.new_context()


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
) -> Path:
    """Persist structured job result, traceback, export metadata, and extracted data JSON."""
    base_dir = Path(client_dir)
    rec_dir = base_dir / "recordings"
    rec_dir.mkdir(parents=True, exist_ok=True)
    rel_key = f"recordings/run_{run_id}_output.json"
    out_path = base_dir / rel_key

    resolved_tb = error_traceback
    if not resolved_tb and isinstance(result, dict):
        resolved_tb = result.get("traceback") or result.get("error_traceback")

    payload = {
        "run_id": run_id,
        "saved_at": datetime.now(timezone.utc).isoformat(),
        "result": result,
        "extracted_data": extracted_data,
        "error_traceback": resolved_tb,
        "export_file": export_file,
    }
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
) -> Optional[Path]:
    """
    Finalize Playwright video or failure screenshot after task completion.

    - In ``failed_only``: deletes the temporary `.webm` if ``success`` is True,
      otherwise saves ``recordings/run_{run_id}.webm`` and mirrors to GCS.
    - In ``all_jobs``: always saves ``recordings/run_{run_id}.webm`` and mirrors to GCS.
    - In ``screenshot_only``: captures ``recordings/run_{run_id}.png`` when ``success`` is False.
    - Prunes recordings older than ``retention_days``.
    """
    mode = normalize_recording_mode(recording_mode)
    base_dir = Path(client_dir) if client_dir else Path.cwd()
    rec_dir = base_dir / "recordings"
    rec_dir.mkdir(parents=True, exist_ok=True)
    saved_artifact: Optional[Path] = None

    try:
        # Capture failure diagnostic screenshot before closing the context
        if not success and mode != "off" and page is not None:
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

        if context is not None:
            await context.close()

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
        prune_expired_recordings(
            base_dir,
            retention_days=retention_days,
            storage_adapter=storage_adapter,
        )

    return saved_artifact
