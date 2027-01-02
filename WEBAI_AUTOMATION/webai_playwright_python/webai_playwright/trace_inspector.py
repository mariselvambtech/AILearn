"""
Isolated Playwright Trace Zip Inspector & Video Chapter Marker helpers (Rule 9).

Provides:
1. ``inspect_trace_zip``: path-validated, zip-bomb-bounded inspection of Playwright
   ``trace.zip`` archives (``*.trace``, ``*.network``, ``*.ndjson``, ``*.jsonl``,
   ``*.json``) extracting paired actions, console/page/action errors, network
   requests, and summary statistics.
2. ``record_video_chapter`` / ``get_video_chapters``: in-memory page chapter
   markers stored on ``page._webai_video_chapters`` without modifying
   ``job_recorder.py``.
3. ``main``: CLI entrypoint supporting ``<trace_path> [--filter ...] [--limit ...] [--json]``.
"""
from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
import json
import math
import os
from pathlib import Path
import sys
import time
from typing import Any, Dict, List, Optional, Set, Tuple, Union
import zipfile

DEFAULT_EXPORT_DIR: Path = (
    Path(__file__).resolve().parent.parent / "recordings"
).resolve(strict=False)

DEFAULT_MAX_TRACE_BYTES: int = 64 * 1024 * 1024
MAX_VIDEO_CHAPTERS: int = 500
VALID_FILTERS: Tuple[str, ...] = ("actions", "errors", "network")
_TRACE_MEMBER_SUFFIXES: Tuple[str, ...] = (
    ".trace",
    ".network",
    ".ndjson",
    ".jsonl",
    ".json",
)
_NETWORK_EVENT_TYPES: Set[str] = {
    "network",
    "network-request",
    "network-response",
    "resource",
    "request",
    "response",
}
_READ_CHUNK_BYTES: int = 64 * 1024


def _error(message: str) -> Dict[str, Any]:
    """Build a structured failure response dictionary."""
    return {"ok": False, "error": message}


def _is_positive_int(value: Any) -> bool:
    """Return True when ``value`` is an integer >= 1 (excluding ``bool``)."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1


def _is_finite_number(value: Any) -> bool:
    """Return True when ``value`` is a finite int or float (excluding ``bool``)."""
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(float(value))
    )


def _as_nonneg_float(value: Any, digits: int = 3) -> Optional[float]:
    """Convert ``value`` to a rounded non-negative finite float, or return ``None``."""
    if not _is_finite_number(value):
        return None
    num = float(value)
    if num < 0.0:
        return None
    return round(num, digits)


def _resolve_export_roots(
    allowed_roots: Optional[Sequence[Union[str, Path]]] = None,
) -> List[Path]:
    """Resolve permitted root directories from explicit args, ``WEBAI_EXPORT_ROOT``, or default."""
    if allowed_roots is not None:
        if isinstance(allowed_roots, (str, bytes)) or not isinstance(allowed_roots, Sequence):
            raise ValueError("allowed_roots must be a non-empty sequence of paths.")
        roots: List[Path] = []
        for entry in allowed_roots:
            if not isinstance(entry, (str, Path)):
                raise ValueError(
                    f"allowed_roots entries must be str or Path, got {type(entry).__name__}."
                )
            entry_str = str(entry)
            if "\x00" in entry_str or not entry_str.strip():
                raise ValueError(f"Invalid entry in allowed_roots: {entry!r}")
            roots.append(Path(entry_str.strip()).expanduser().resolve(strict=False))
        if not roots:
            raise ValueError("allowed_roots must not be empty.")
        return roots

    env_root = (os.getenv("WEBAI_EXPORT_ROOT") or "").strip()
    if env_root:
        parts = [part.strip() for part in env_root.split(os.pathsep) if part.strip()]
        if parts:
            return [Path(part).expanduser().resolve(strict=False) for part in parts]

    return [DEFAULT_EXPORT_DIR.resolve(strict=False)]


def _validate_export_path(
    output_path: Union[str, Path],
    allowed_roots: Optional[Sequence[Union[str, Path]]] = None,
) -> Path:
    """Validate a path against null bytes, directory targets, and root containment."""
    if not isinstance(output_path, (str, Path)):
        raise ValueError(
            f"trace_path must be a str or Path, got {type(output_path).__name__}."
        )

    raw = str(output_path)
    if "\x00" in raw or not raw.strip():
        raise ValueError(f"Invalid trace path: {output_path!r}")

    cleaned = raw.strip()
    if cleaned in (".", "..") or cleaned.endswith(("/", "\\")):
        raise ValueError(f"Trace path must reference a file, got {output_path!r}")

    roots = _resolve_export_roots(allowed_roots=allowed_roots)
    candidate = Path(cleaned).expanduser()
    if candidate.is_absolute():
        resolved = candidate.resolve(strict=False)
    else:
        resolved = (roots[0] / candidate).resolve(strict=False)

    if not any(resolved.is_relative_to(root) for root in roots):
        raise PermissionError(
            f"Trace path '{resolved}' is outside allowed directories."
        )

    if resolved in roots or (resolved.exists() and resolved.is_dir()):
        raise ValueError(f"Trace path must be a file path, not a directory: '{resolved}'")

    return resolved


def _normalize_filter_type(filter_type: Optional[str]) -> Optional[str]:
    """Validate and normalize ``filter_type`` in ``{None, 'actions', 'errors', 'network'}``."""
    if filter_type is None:
        return None
    if not isinstance(filter_type, str):
        raise ValueError(
            f"filter_type must be a string or None, got {type(filter_type).__name__}."
        )
    cleaned = filter_type.strip().lower()
    if cleaned not in VALID_FILTERS:
        supported = ", ".join(VALID_FILTERS)
        raise ValueError(
            f"Invalid filter_type {filter_type!r}; expected one of: {supported}."
        )
    return cleaned


def _extract_error_message(value: Any, _depth: int = 0) -> Optional[str]:
    """Extract a readable error message string from Playwright/synthetic error payloads."""
    if value is None or _depth > 5:
        return None
    if isinstance(value, str):
        text = value.strip()
        return text if text else None
    if isinstance(value, Mapping):
        nested = value.get("error")
        if nested is not None and nested is not value:
            nested_msg = _extract_error_message(nested, _depth + 1)
            if nested_msg:
                return nested_msg
        for key in ("message", "text", "reason", "detail", "stack", "name"):
            candidate = value.get(key)
            if isinstance(candidate, str) and candidate.strip():
                return candidate.strip()
        return None
    text = str(value).strip()
    return text if text else None


def _is_trace_member(filename: str, is_dir: bool) -> bool:
    """Return True when a zip member is an inspectable trace/network NDJSON or JSON entry."""
    if is_dir:
        return False
    normalized = filename.replace("\\", "/").lstrip("/").lower()
    if not normalized:
        return False
    if normalized.startswith("resources/") or "/resources/" in normalized:
        return False
    return normalized.endswith(_TRACE_MEMBER_SUFFIXES)


def _read_member_bounded(
    zf: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    remaining_bytes: int,
) -> bytes:
    """Read a zip member while enforcing the cumulative uncompressed ``max_bytes`` ceiling."""
    if info.file_size < 0 or info.file_size > remaining_bytes:
        raise ValueError(
            f"Trace member '{info.filename}' uncompressed size ({info.file_size} bytes) "
            f"exceeds remaining max_bytes budget ({remaining_bytes} bytes)."
        )

    chunks: List[bytes] = []
    total_read = 0
    with zf.open(info, mode="r") as member_fp:
        while True:
            chunk = member_fp.read(_READ_CHUNK_BYTES)
            if not chunk:
                break
            total_read += len(chunk)
            if total_read > remaining_bytes:
                raise ValueError(
                    f"Trace member '{info.filename}' decompressed output exceeds max_bytes limit."
                )
            chunks.append(chunk)
    return b"".join(chunks)


def _parse_member_events(raw_bytes: bytes, member_name: str) -> List[Dict[str, Any]]:
    """Parse NDJSON lines (or a JSON list/object in ``.json`` members) into dict events."""
    text = raw_bytes.decode("utf-8", errors="replace").strip()
    if not text:
        return []

    if member_name.lower().endswith(".json"):
        if text.startswith("["):
            try:
                parsed_json = json.loads(text)
                if isinstance(parsed_json, list):
                    return [item for item in parsed_json if isinstance(item, dict)]
            except json.JSONDecodeError:
                pass
        elif text.startswith("{"):
            try:
                parsed_obj = json.loads(text)
                if isinstance(parsed_obj, dict):
                    return [parsed_obj]
            except json.JSONDecodeError:
                pass

    events: List[Dict[str, Any]] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            events.append(obj)
    return events


def _derive_api_name(obj: Dict[str, Any]) -> Optional[str]:
    """Resolve an action's API name from ``apiName``, ``title``, or ``class``/``method``."""
    api_name = obj.get("apiName")
    if isinstance(api_name, str) and api_name.strip():
        return api_name.strip()
    title = obj.get("title")
    if isinstance(title, str) and title.strip():
        return title.strip()
    cls = obj.get("class")
    method = obj.get("method")
    if isinstance(cls, str) and cls.strip() and isinstance(method, str) and method.strip():
        return f"{cls.strip()}.{method.strip()}"
    if isinstance(method, str) and method.strip():
        return method.strip()
    return None


def _record_timestamp(value: Any, timestamps: List[float]) -> None:
    """Record a valid non-negative finite millisecond timestamp into ``timestamps``."""
    num = _as_nonneg_float(value)
    if num is not None:
        timestamps.append(num)


def _extract_console_message(obj: Dict[str, Any]) -> str:
    """Extract text from a Playwright or synthetic console trace entry."""
    for key in ("text", "message"):
        val = obj.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    args = obj.get("args")
    if isinstance(args, list):
        parts: List[str] = []
        for item in args:
            if isinstance(item, dict):
                preview = item.get("value") if item.get("value") is not None else item.get("preview")
                if preview is not None:
                    parts.append(str(preview))
            elif item is not None:
                parts.append(str(item))
        if parts:
            return " ".join(parts).strip()
    return ""


def _build_network_entry(obj: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Normalize a Playwright ``resource-snapshot`` or direct network entry."""
    obj_type = str(obj.get("type") or "").strip()
    if obj_type == "resource-snapshot":
        snap = obj.get("snapshot")
        if not isinstance(snap, dict):
            return None
        req = snap.get("request") if isinstance(snap.get("request"), dict) else {}
        resp = snap.get("response") if isinstance(snap.get("response"), dict) else {}
        url = req.get("url") or snap.get("url") or obj.get("url")
        method = req.get("method") or snap.get("method") or obj.get("method")
        raw_status = resp.get("status") if "status" in resp else snap.get("status")
        status = (
            raw_status
            if isinstance(raw_status, int) and not isinstance(raw_status, bool)
            else None
        )
        duration_ms = _as_nonneg_float(snap.get("time"))
        if duration_ms is None:
            raw_start = (
                snap.get("startTime")
                if snap.get("startTime") is not None
                else obj.get("startTime")
            )
            raw_end = (
                snap.get("endTime")
                if snap.get("endTime") is not None
                else obj.get("endTime")
            )
            start_t = _as_nonneg_float(raw_start)
            end_t = _as_nonneg_float(raw_end)
            if start_t is not None and end_t is not None:
                duration_ms = round(max(0.0, end_t - start_t), 3)
        error = _extract_error_message(
            resp.get("_failureText")
            or snap.get("_failureText")
            or resp.get("error")
            or snap.get("error")
            or obj.get("error")
        )
    else:
        url = obj.get("url")
        method = obj.get("method")
        raw_status = obj.get("status")
        status = (
            raw_status
            if isinstance(raw_status, int) and not isinstance(raw_status, bool)
            else None
        )
        duration_ms = _as_nonneg_float(obj.get("duration_ms"))
        if duration_ms is None:
            duration_ms = _as_nonneg_float(obj.get("time"))
        if duration_ms is None:
            start_t = _as_nonneg_float(obj.get("startTime"))
            end_t = _as_nonneg_float(obj.get("endTime"))
            if start_t is not None and end_t is not None:
                duration_ms = round(max(0.0, end_t - start_t), 3)
        error = _extract_error_message(
            obj.get("error") or obj.get("_failureText") or obj.get("failure")
        )

    if not url and status is None and error is None:
        return None

    failed = bool((status is not None and (status >= 400 or status < 0)) or error)
    return {
        "url": url,
        "method": method,
        "status": status,
        "duration_ms": duration_ms,
        "failed": failed,
        "error": error,
    }


def _parse_trace_events(
    member_events: List[Tuple[str, List[Dict[str, Any]]]],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]], float]:
    """Extract normalized ``actions``, ``errors``, ``network``, and total ``duration_ms``."""
    actions: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    network: List[Dict[str, Any]] = []
    actions_by_call_id: Dict[str, Dict[str, Any]] = {}
    recorded_action_error_ids: Set[str] = set()
    timestamps: List[float] = []

    for member_name, events in member_events:
        is_network_member = member_name.lower().endswith(".network")
        for obj in events:
            _record_timestamp(obj.get("startTime"), timestamps)
            _record_timestamp(obj.get("endTime"), timestamps)
            _record_timestamp(obj.get("time"), timestamps)

            obj_type = str(obj.get("type") or "").strip()
            call_id = obj.get("callId") if isinstance(obj.get("callId"), str) else None

            if obj_type in ("before", "action"):
                params = obj.get("params") if isinstance(obj.get("params"), dict) else {}
                url = obj.get("url") or params.get("url")
                start_time = _as_nonneg_float(obj.get("startTime"))
                end_time = _as_nonneg_float(obj.get("endTime"))
                if start_time is not None and end_time is not None:
                    duration_ms: Optional[float] = round(max(0.0, end_time - start_time), 3)
                else:
                    duration_ms = _as_nonneg_float(obj.get("duration_ms"))
                err_msg = _extract_error_message(obj.get("error"))
                action_rec: Dict[str, Any] = {
                    "callId": call_id,
                    "apiName": _derive_api_name(obj),
                    "title": obj.get("title"),
                    "method": obj.get("method"),
                    "params": dict(params),
                    "url": url,
                    "startTime": start_time,
                    "endTime": end_time,
                    "duration_ms": duration_ms,
                    "error": err_msg,
                }
                actions.append(action_rec)
                if call_id:
                    actions_by_call_id[call_id] = action_rec
                if err_msg:
                    errors.append(
                        {
                            "source": "action",
                            "level": "error",
                            "message": err_msg,
                            "callId": call_id,
                            "apiName": action_rec["apiName"],
                            "time": end_time if end_time is not None else start_time,
                        }
                    )
                    if call_id:
                        recorded_action_error_ids.add(call_id)
                continue

            if obj_type == "after":
                end_time = _as_nonneg_float(obj.get("endTime"))
                err_msg = _extract_error_message(obj.get("error"))
                if call_id and call_id in actions_by_call_id:
                    paired = actions_by_call_id[call_id]
                    if end_time is not None:
                        paired["endTime"] = end_time
                        if paired["startTime"] is not None:
                            paired["duration_ms"] = round(
                                max(0.0, end_time - float(paired["startTime"])), 3
                            )
                    if err_msg:
                        paired["error"] = err_msg
                        if call_id not in recorded_action_error_ids:
                            errors.append(
                                {
                                    "source": "action",
                                    "level": "error",
                                    "message": err_msg,
                                    "callId": call_id,
                                    "apiName": paired["apiName"],
                                    "time": end_time,
                                }
                            )
                            recorded_action_error_ids.add(call_id)
                elif err_msg:
                    errors.append(
                        {
                            "source": "action",
                            "level": "error",
                            "message": err_msg,
                            "callId": call_id,
                            "apiName": _derive_api_name(obj),
                            "time": end_time,
                        }
                    )
                continue

            if obj_type == "console":
                raw_level = str(
                    obj.get("level") or obj.get("messageType") or ""
                ).strip().lower()
                if raw_level in ("error", "warning", "warn"):
                    norm_level = "warning" if raw_level == "warn" else raw_level
                    raw_ts = (
                        obj.get("time")
                        if obj.get("time") is not None
                        else obj.get("timestamp")
                    )
                    errors.append(
                        {
                            "source": "console",
                            "level": norm_level,
                            "message": _extract_console_message(obj),
                            "time": _as_nonneg_float(raw_ts),
                            "location": obj.get("location"),
                        }
                    )
                continue

            event_method = str(obj.get("method") or "").strip()
            if obj_type in ("pageError", "error") or (
                obj_type == "event" and event_method in ("pageError", "error")
            ):
                params = obj.get("params") if isinstance(obj.get("params"), dict) else {}
                err_payload = (
                    obj.get("error")
                    if obj.get("error") is not None
                    else params.get("error")
                )
                msg = (
                    _extract_error_message(err_payload)
                    or _extract_error_message(obj.get("message") or obj.get("text"))
                    or "Unknown page error"
                )
                source_tag = (
                    "pageError"
                    if (obj_type == "pageError" or event_method == "pageError")
                    else "error"
                )
                raw_ts = (
                    obj.get("time")
                    if obj.get("time") is not None
                    else obj.get("timestamp")
                )
                errors.append(
                    {
                        "source": source_tag,
                        "level": "error",
                        "message": msg,
                        "time": _as_nonneg_float(raw_ts),
                    }
                )
                continue

            if (
                obj_type == "resource-snapshot"
                or obj_type.lower() in _NETWORK_EVENT_TYPES
                or (is_network_member and "url" in obj)
            ):
                net_entry = _build_network_entry(obj)
                if net_entry is not None:
                    network.append(net_entry)

    duration_ms = 0.0
    if timestamps:
        span = round(max(0.0, max(timestamps) - min(timestamps)), 3)
        if span > 0.0:
            duration_ms = span
    if duration_ms == 0.0:
        action_durations = [
            float(item["duration_ms"])
            for item in actions
            if item.get("duration_ms") is not None
        ]
        if action_durations:
            duration_ms = round(sum(action_durations), 3)

    return actions, errors, network, duration_ms


def inspect_trace_zip(
    trace_path: Union[str, Path],
    *,
    filter_type: Optional[str] = None,
    limit: int = 50,
    allowed_roots: Optional[Sequence[Union[str, Path]]] = None,
    max_bytes: int = DEFAULT_MAX_TRACE_BYTES,
) -> Dict[str, Any]:
    """
    Inspect a Playwright ``trace.zip`` archive safely and return structured telemetry.

    Enforces path containment under ``allowed_roots`` / ``WEBAI_EXPORT_ROOT`` /
    ``DEFAULT_EXPORT_DIR`` (``<CLIENT_DIR>/recordings``), validates parameters, and
    caps total decompressed trace member bytes at ``max_bytes``.
    """
    try:
        normalized_filter = _normalize_filter_type(filter_type)
    except ValueError as exc:
        return _error(str(exc))

    if not _is_positive_int(limit):
        return _error(f"limit must be a positive integer >= 1, got {limit!r}.")
    if not _is_positive_int(max_bytes):
        return _error(f"max_bytes must be a positive integer >= 1, got {max_bytes!r}.")

    try:
        resolved = _validate_export_path(trace_path, allowed_roots=allowed_roots)
    except (ValueError, PermissionError, OSError) as exc:
        return _error(f"{type(exc).__name__}: {exc}")

    if not resolved.exists():
        return _error(f"Trace file not found: '{resolved}'")
    if not resolved.is_file():
        return _error(f"Trace path is not a file: '{resolved}'")

    member_events: List[Tuple[str, List[Dict[str, Any]]]] = []
    remaining_budget = max_bytes

    try:
        with zipfile.ZipFile(resolved, mode="r") as zf:
            for info in zf.infolist():
                if not _is_trace_member(info.filename, info.is_dir()):
                    continue
                raw_bytes = _read_member_bounded(zf, info, remaining_budget)
                remaining_budget -= len(raw_bytes)
                events = _parse_member_events(raw_bytes, info.filename)
                member_events.append((info.filename, events))
    except (zipfile.BadZipFile, OSError, EOFError, ValueError, RuntimeError) as exc:
        return _error(f"Failed to inspect trace zip '{resolved}': {exc}")

    all_actions, all_errors, all_network, total_duration_ms = _parse_trace_events(member_events)
    failed_network = sum(1 for item in all_network if item.get("failed"))

    summary: Dict[str, Any] = {
        "total_actions": len(all_actions),
        "total_errors": len(all_errors),
        "total_network": len(all_network),
        "failed_network": failed_network,
        "duration_ms": total_duration_ms,
    }

    return {
        "ok": True,
        "path": str(resolved),
        "filter": normalized_filter,
        "summary": summary,
        "actions": all_actions[:limit] if normalized_filter in (None, "actions") else [],
        "errors": all_errors[:limit] if normalized_filter in (None, "errors") else [],
        "network": all_network[:limit] if normalized_filter in (None, "network") else [],
    }


def record_video_chapter(
    page: Any,
    title: str,
    *,
    timestamp_ms: Optional[float] = None,
    category: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Record a video chapter marker onto ``page._webai_video_chapters``.

    Initializes ``page._webai_chapter_t0_mono`` on the first call when ``timestamp_ms``
    is omitted and retains at most ``MAX_VIDEO_CHAPTERS`` entries.
    """
    if page is None:
        return _error("Missing required 'page' argument.")

    if not isinstance(title, str) or not title.strip():
        return _error(f"Chapter title must be a non-empty string, got {title!r}.")
    clean_title = title.strip()

    if timestamp_ms is not None:
        if not _is_finite_number(timestamp_ms) or float(timestamp_ms) < 0.0:
            return _error(
                f"timestamp_ms must be a finite number >= 0, got {timestamp_ms!r}."
            )
        resolved_ts = round(float(timestamp_ms), 3)
    else:
        t0 = getattr(page, "_webai_chapter_t0_mono", None)
        if not _is_finite_number(t0):
            t0 = time.monotonic()
            setattr(page, "_webai_chapter_t0_mono", float(t0))
        resolved_ts = round(max(0.0, (time.monotonic() - float(t0)) * 1000.0), 3)

    clean_category: Optional[str] = None
    if category is not None:
        if not isinstance(category, str):
            return _error(
                f"category must be a string or None, got {type(category).__name__}."
            )
        stripped_cat = category.strip()
        clean_category = stripped_cat if stripped_cat else None

    clean_metadata: Dict[str, Any] = {}
    if metadata is not None:
        if not isinstance(metadata, Mapping):
            return _error(
                f"metadata must be a mapping or None, got {type(metadata).__name__}."
            )
        clean_metadata = dict(metadata)

    existing = getattr(page, "_webai_video_chapters", None)
    if not isinstance(existing, list):
        existing = []
        setattr(page, "_webai_video_chapters", existing)

    chapter: Dict[str, Any] = {
        "title": clean_title,
        "timestamp_ms": resolved_ts,
        "category": clean_category,
        "metadata": clean_metadata,
        "recorded_at": time.time(),
    }
    existing.append(chapter)
    if len(existing) > MAX_VIDEO_CHAPTERS:
        del existing[: len(existing) - MAX_VIDEO_CHAPTERS]

    chapter_copy = dict(chapter)
    chapter_copy["metadata"] = dict(clean_metadata)
    return {
        "ok": True,
        "chapter": chapter_copy,
        "count": len(existing),
    }


def get_video_chapters(page: Any) -> List[Dict[str, Any]]:
    """Return a defensive copy of ``page._webai_video_chapters`` (or ``[]`` if unset)."""
    if page is None:
        return []
    raw = getattr(page, "_webai_video_chapters", None)
    if not isinstance(raw, list):
        return []
    copied: List[Dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        entry = dict(item)
        if isinstance(entry.get("metadata"), dict):
            entry["metadata"] = dict(entry["metadata"])
        copied.append(entry)
    return copied


def _format_human_report(result: Dict[str, Any]) -> str:
    """Render an inspection payload as a concise human-readable text report."""
    summary = result["summary"]
    lines: List[str] = [
        f"Trace: {result['path']}",
        (
            "Summary: "
            f"actions={summary['total_actions']}, "
            f"errors={summary['total_errors']}, "
            f"network={summary['total_network']} (failed={summary['failed_network']}), "
            f"duration_ms={summary['duration_ms']}"
        ),
    ]
    if result["actions"]:
        lines.append(f"Actions ({len(result['actions'])}):")
        for idx, act in enumerate(result["actions"], start=1):
            label = act.get("apiName") or act.get("title") or act.get("method") or "action"
            dur = f"{act['duration_ms']}ms" if act.get("duration_ms") is not None else "n/a"
            err_suffix = f" [ERROR: {act['error']}]" if act.get("error") else ""
            lines.append(f"  {idx}. {label} ({dur}){err_suffix}")
    if result["errors"]:
        lines.append(f"Errors ({len(result['errors'])}):")
        for idx, err in enumerate(result["errors"], start=1):
            lines.append(
                f"  {idx}. [{err.get('source', 'error')}/{err.get('level', 'error')}] "
                f"{err.get('message', '')}"
            )
    if result["network"]:
        lines.append(f"Network ({len(result['network'])}):")
        for idx, req in enumerate(result["network"], start=1):
            status = req.get("status")
            status_str = str(status) if status is not None else "n/a"
            flag = " FAILED" if req.get("failed") else ""
            lines.append(
                f"  {idx}. {req.get('method') or '?'} {req.get('url') or ''} "
                f"-> {status_str}{flag}"
            )
    return "\n".join(lines)


def _build_arg_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser for ``trace_inspector``."""
    parser = argparse.ArgumentParser(
        prog="trace_inspector",
        description="Inspect Playwright trace.zip archives for actions, errors, and network activity.",
    )
    parser.add_argument(
        "trace_path",
        help="Path to the Playwright trace.zip archive.",
    )
    parser.add_argument(
        "--filter",
        dest="filter_type",
        default=None,
        help="Optional bucket filter: actions, errors, or network.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=50,
        help="Maximum items per bucket to output (default: 50).",
    )
    parser.add_argument(
        "--json",
        dest="as_json",
        action="store_true",
        help="Output structured JSON.",
    )
    parser.add_argument(
        "--allowed-root",
        dest="allowed_roots",
        action="append",
        default=None,
        help="Optional allowed root directory (repeatable).",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entrypoint supporting ``<trace_path> [--filter ...] [--limit 50] [--json]``."""
    parser = _build_arg_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    result = inspect_trace_zip(
        args.trace_path,
        filter_type=args.filter_type,
        limit=args.limit,
        allowed_roots=args.allowed_roots,
    )
    if not result.get("ok"):
        if args.as_json:
            print(json.dumps(result, indent=2), file=sys.stderr)
        else:
            print(f"Error: {result.get('error', 'Unknown error')}", file=sys.stderr)
        return 1

    if args.as_json:
        print(json.dumps(result, indent=2))
    else:
        print(_format_human_report(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
