"""
Opt-in CDP heap memory diagnostics for Chromium Playwright pages (Rule 9).

Provides ``get_heap_usage`` and ``take_heap_snapshot`` as an isolated helper
module without mutating core execution loops. All operations are:
1. Privacy-gated first under Decision 45 (fail closed whenever ``private_task``,
   ``_webai_private_task``, or ``_webai_telemetry.private_task`` is set on
   either ``page`` or ``page.context``).
2. Opt-in and default-OFF via ``memory_debug_enabled`` / ``allow_memory_debug``
   (an explicit ``allow_memory_debug=False`` always overrides environment flags).
3. Bounded by ``max_bytes`` during chunk streaming and path-contained for
   filesystem output inside ``allowed_roots``, ``WEBAI_EXPORT_ROOT``, or
   ``<CLIENT_DIR>/recordings``.
"""
from __future__ import annotations

import asyncio
from collections.abc import Sequence
import inspect
import logging
import math
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Type, Union

from .export_media import DEFAULT_EXPORT_DIR as _EXPORT_DEFAULT_DIR
from .export_media import _validate_export_path

_LOGGER = logging.getLogger(__name__)

_PLAYWRIGHT_ERRORS: Tuple[Type[BaseException], ...]
try:
    from playwright.async_api import Error as _PlaywrightError

    _PLAYWRIGHT_ERRORS = (_PlaywrightError,)
except ImportError:
    _PLAYWRIGHT_ERRORS = ()

_HANDLED_ERRORS: Tuple[Type[BaseException], ...] = (
    AttributeError,
    TypeError,
    ValueError,
    RuntimeError,
    NotImplementedError,
    OSError,
    TimeoutError,
    asyncio.TimeoutError,
) + _PLAYWRIGHT_ERRORS

DEFAULT_MAX_SNAPSHOT_BYTES: int = 16 * 1024 * 1024
MAX_SNAPSHOT_PREVIEW_CHARS: int = 4096
DEFAULT_RECORDINGS_DIR: Path = _EXPORT_DEFAULT_DIR

_ENV_TRUTHY = frozenset({"1", "true", "yes", "on"})
_PRIVACY_BLOCKED_MSG = (
    "Memory debugging is disabled during private/auth-marked tasks (Decision 45)."
)
_DISABLED_MSG = "Memory debugging is disabled (allow_memory_debug=False)."


def _error(message: str) -> Dict[str, Any]:
    """Return a structured failure payload."""
    return {"ok": False, "error": message}


def _privacy_blocked() -> Dict[str, Any]:
    """Return the Decision 45 fail-closed payload."""
    return {
        "ok": False,
        "privacy_blocked": True,
        "error": _PRIVACY_BLOCKED_MSG,
    }


async def _maybe_await(value: Any) -> Any:
    """Await ``value`` when awaitable, else return it unchanged (sync/mock-safe)."""
    if inspect.isawaitable(value):
        return await value
    return value


def memory_debug_enabled(allow_memory_debug: Optional[bool] = None) -> bool:
    """
    Resolve whether CDP memory debugging is permitted (default OFF).

    - ``allow_memory_debug is False``: ALWAYS returns ``False``, overriding env.
    - ``allow_memory_debug is True``: returns ``True``.
    - ``allow_memory_debug is None``: checks ``WEBAI_ALLOW_MEMORY_DEBUG`` for
      ``{"1", "true", "yes", "on"}`` (case-insensitive).
    - Any other non-boolean value fails closed with ``False``.
    """
    if allow_memory_debug is False:
        return False
    if allow_memory_debug is True:
        return True
    if allow_memory_debug is None:
        raw = (os.getenv("WEBAI_ALLOW_MEMORY_DEBUG", "") or "").strip().lower()
        return raw in _ENV_TRUTHY
    return False


def _has_private_flag(obj: Any) -> bool:
    """Return True when ``obj`` or its attached telemetry explicitly marks ``private_task``."""
    if obj is None:
        return False
    if getattr(obj, "_webai_private_task", False) is True:
        return True
    telemetry = getattr(obj, "_webai_telemetry", None)
    if getattr(telemetry, "private_task", False) is True:
        return True
    return False


def _is_private_target(target: Any, private_task: bool = False) -> bool:
    """
    Determine whether ``target`` or explicit ``private_task`` requires Decision 45 blocking.

    Checks explicit ``private_task`` as well as ``_webai_private_task`` and
    ``_webai_telemetry.private_task`` on both ``target`` and ``target.context``.
    """
    if private_task:
        return True
    if target is None:
        return False
    if _has_private_flag(target):
        return True
    ctx = getattr(target, "context", None)
    if ctx is not None and ctx is not target and _has_private_flag(ctx):
        return True
    return False


async def _open_cdp_session(
    page: Any,
    cdp_session_factory: Optional[Any],
) -> Tuple[Optional[Any], bool, Optional[str]]:
    """
    Acquire a CDP session via ``cdp_session_factory`` or ``page.context.new_cdp_session``.

    Returns ``(session, owned_by_module, error_message)``. Sessions created
    internally via ``page.context.new_cdp_session`` have ``owned_by_module=True``
    so callers can detach them in ``finally:``.
    """
    session: Any = None
    owned = False

    if cdp_session_factory is not None:
        if not callable(cdp_session_factory):
            return None, False, "cdp_session_factory must be callable."
        try:
            call_with_page = True
            try:
                sig = inspect.signature(cdp_session_factory)
                has_var_pos = any(
                    p.kind == inspect.Parameter.VAR_POSITIONAL
                    for p in sig.parameters.values()
                )
                if len(sig.parameters) == 0 and not has_var_pos:
                    call_with_page = False
            except (ValueError, TypeError):
                call_with_page = True
            session = await _maybe_await(
                cdp_session_factory(page) if call_with_page else cdp_session_factory()
            )
        except _HANDLED_ERRORS as exc:
            return None, False, f"CDP session factory failed: {exc}"
    else:
        if page is None:
            return None, False, "page must not be None when cdp_session_factory is omitted."
        ctx = getattr(page, "context", None)
        new_cdp_fn = getattr(ctx, "new_cdp_session", None)
        if not callable(new_cdp_fn):
            return (
                None,
                False,
                "CDP session unavailable: page.context.new_cdp_session requires a Chromium browser.",
            )
        try:
            session = await _maybe_await(new_cdp_fn(page))
            owned = True
        except _HANDLED_ERRORS as exc:
            return None, False, f"CDP session unavailable: {exc}"

    if session is None or not callable(getattr(session, "send", None)):
        return None, owned, "Acquired CDP session is invalid or does not expose .send(...)."

    return session, owned, None


async def _detach_cdp_session(cdp_session: Any, owned: bool) -> None:
    """Best-effort detach for module-owned CDP sessions inside ``finally:``."""
    if not owned or cdp_session is None:
        return
    detach_fn = getattr(cdp_session, "detach", None)
    if callable(detach_fn):
        try:
            await _maybe_await(detach_fn())
        except _HANDLED_ERRORS as exc:
            _LOGGER.debug("Failed to detach CDP session cleanly: %s", exc)


def _validate_max_bytes(max_bytes: Any) -> Optional[str]:
    """Validate ``max_bytes`` as an integer >= 1 (explicitly rejecting booleans)."""
    if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes < 1:
        return "max_bytes must be a positive integer (>= 1; bool is not allowed)."
    return None


def _validate_snapshot_output_path(
    output_path: Union[str, Path],
    allowed_roots: Optional[Sequence[Union[str, Path]]],
) -> Union[Path, str]:
    """
    Validate ``output_path`` containment inside permitted export roots.

    Returns a resolved ``Path`` on success, or an error string on rejection.
    """
    if not isinstance(output_path, (str, Path)):
        return f"output_path must be a str or Path, got {type(output_path).__name__}."
    raw_str = str(output_path)
    if "\x00" in raw_str or not raw_str.strip():
        return f"Invalid output_path: {output_path!r}"
    if raw_str.strip().endswith(("/", "\\")):
        return f"output_path must reference a file path, not a directory: {output_path!r}"

    effective_roots: Optional[Sequence[Union[str, Path]]]
    if allowed_roots is not None:
        if isinstance(allowed_roots, (str, bytes, bytearray)) or not isinstance(allowed_roots, Sequence):
            return "allowed_roots must be a non-empty sequence of paths."
        if len(allowed_roots) == 0:
            return "allowed_roots must not be empty."
        for item in allowed_roots:
            if not isinstance(item, (str, Path)):
                return f"allowed_roots entries must be str or Path, got {type(item).__name__}."
            item_str = str(item)
            if "\x00" in item_str or not item_str.strip():
                return f"Invalid entry in allowed_roots: {item!r}"
        effective_roots = allowed_roots
    elif (os.getenv("WEBAI_EXPORT_ROOT") or "").strip():
        effective_roots = None
    else:
        effective_roots = [DEFAULT_RECORDINGS_DIR]

    try:
        return _validate_export_path(output_path, allowed_roots=effective_roots)
    except (ValueError, PermissionError, TypeError, OSError) as exc:
        return str(exc)


def _is_valid_non_negative_number(value: Any) -> bool:
    """Return True if ``value`` is a finite non-negative int/float (excluding bool)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return math.isfinite(float(value)) and float(value) >= 0.0


async def get_heap_usage(
    page: Any,
    *,
    allow_memory_debug: Optional[bool] = False,
    private_task: bool = False,
    cdp_session_factory: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    Query Chromium JS heap usage via CDP ``Runtime.getHeapUsage``.

    Enforces Decision 45 privacy blocking first, then the default-OFF opt-in
    gate (``allow_memory_debug``). Degrades cleanly with ``{"ok": False, "error": ...}``
    when CDP is unavailable or fails.
    """
    if _is_private_target(page, private_task=private_task):
        return _privacy_blocked()

    if not memory_debug_enabled(allow_memory_debug):
        return _error(_DISABLED_MSG)

    cdp_session, owned, open_err = await _open_cdp_session(page, cdp_session_factory)
    if open_err is not None or cdp_session is None:
        await _detach_cdp_session(cdp_session, owned)
        return _error(open_err or "CDP session unavailable.")

    try:
        raw = await _maybe_await(cdp_session.send("Runtime.getHeapUsage"))
    except _HANDLED_ERRORS as exc:
        return _error(f"Runtime.getHeapUsage failed: {exc}")
    finally:
        await _detach_cdp_session(cdp_session, owned)

    if not isinstance(raw, dict):
        return _error(f"Unexpected Runtime.getHeapUsage response type: {type(raw).__name__}.")

    used_raw = raw.get("usedSize")
    total_raw = raw.get("totalSize")
    if not _is_valid_non_negative_number(used_raw) or not _is_valid_non_negative_number(total_raw):
        return _error(f"Invalid Runtime.getHeapUsage payload: {raw!r}")

    used_size = int(used_raw)
    total_size = int(total_raw)
    return {
        "ok": True,
        "usedSize": used_size,
        "totalSize": total_size,
        "used_mb": used_size / (1024 * 1024),
        "total_mb": total_size / (1024 * 1024),
    }


async def take_heap_snapshot(
    page: Any,
    *,
    output_path: Optional[Union[str, Path]] = None,
    allow_memory_debug: Optional[bool] = False,
    private_task: bool = False,
    max_bytes: int = DEFAULT_MAX_SNAPSHOT_BYTES,
    allowed_roots: Optional[Sequence[Union[str, Path]]] = None,
    cdp_session_factory: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    Capture a Chromium V8 heap snapshot via CDP ``HeapProfiler.takeHeapSnapshot``.

    Checks Decision 45 privacy first, then ``memory_debug_enabled``, validates
    ``max_bytes`` and optional ``output_path`` containment, streams chunks via
    ``HeapProfiler.addHeapSnapshotChunk`` up to ``max_bytes``, and always sends
    ``HeapProfiler.disable`` (plus detaching the listener if supported) in
    ``finally:``.
    """
    if _is_private_target(page, private_task=private_task):
        return _privacy_blocked()

    if not memory_debug_enabled(allow_memory_debug):
        return _error(_DISABLED_MSG)

    max_err = _validate_max_bytes(max_bytes)
    if max_err is not None:
        return _error(max_err)

    validated_path: Optional[Path] = None
    if output_path is not None:
        path_or_err = _validate_snapshot_output_path(output_path, allowed_roots)
        if isinstance(path_or_err, str):
            return _error(path_or_err)
        validated_path = path_or_err

    cdp_session, owned, open_err = await _open_cdp_session(page, cdp_session_factory)
    if open_err is not None or cdp_session is None:
        await _detach_cdp_session(cdp_session, owned)
        return _error(open_err or "CDP session unavailable.")

    on_fn = getattr(cdp_session, "on", None)
    if not callable(on_fn):
        await _detach_cdp_session(cdp_session, owned)
        return _error("CDP session does not expose .on(...) for HeapProfiler chunk streaming.")

    chunks: List[str] = []
    total_bytes = 0
    chunk_count = 0
    size_exceeded = False
    exceeded_bytes = 0

    def _on_chunk(params: Any) -> None:
        nonlocal total_bytes, chunk_count, size_exceeded, exceeded_bytes
        if size_exceeded or not isinstance(params, dict):
            return
        raw_chunk = params.get("chunk")
        if isinstance(raw_chunk, str):
            chunk_str = raw_chunk
            chunk_len = len(raw_chunk.encode("utf-8"))
        elif isinstance(raw_chunk, (bytes, bytearray)):
            chunk_bytes = bytes(raw_chunk)
            chunk_len = len(chunk_bytes)
            chunk_str = chunk_bytes.decode("utf-8", errors="replace")
        else:
            return

        if total_bytes + chunk_len > max_bytes:
            size_exceeded = True
            exceeded_bytes = total_bytes + chunk_len
            chunks.clear()
            return

        chunks.append(chunk_str)
        total_bytes += chunk_len
        chunk_count += 1

    listener_registered = False
    profiler_enabled = False
    stream_error: Optional[str] = None

    try:
        on_fn("HeapProfiler.addHeapSnapshotChunk", _on_chunk)
        listener_registered = True
        await _maybe_await(cdp_session.send("HeapProfiler.enable"))
        profiler_enabled = True
        await _maybe_await(
            cdp_session.send("HeapProfiler.takeHeapSnapshot", {"reportProgress": False})
        )
    except _HANDLED_ERRORS as exc:
        stream_error = f"Heap snapshot failed: {exc}"
    finally:
        if profiler_enabled:
            try:
                await _maybe_await(cdp_session.send("HeapProfiler.disable"))
            except _HANDLED_ERRORS as exc:
                _LOGGER.debug("HeapProfiler.disable failed during cleanup: %s", exc)

        if listener_registered:
            remove_fn = getattr(cdp_session, "remove_listener", None) or getattr(
                cdp_session, "off", None
            )
            if callable(remove_fn):
                try:
                    remove_fn("HeapProfiler.addHeapSnapshotChunk", _on_chunk)
                except _HANDLED_ERRORS as exc:
                    _LOGGER.debug("Failed to detach HeapProfiler chunk listener: %s", exc)

        await _detach_cdp_session(cdp_session, owned)

    if stream_error is not None:
        return _error(stream_error)

    if size_exceeded:
        return _error(
            f"Heap snapshot exceeded max_bytes limit ({max_bytes} bytes; received {exceeded_bytes} bytes)."
        )

    snapshot_text = "".join(chunks)
    snapshot_bytes = snapshot_text.encode("utf-8")
    if len(snapshot_bytes) > max_bytes:
        return _error(
            f"Heap snapshot exceeded max_bytes limit ({max_bytes} bytes; received {len(snapshot_bytes)} bytes)."
        )

    if validated_path is not None:
        try:
            validated_path.parent.mkdir(parents=True, exist_ok=True)
            validated_path.write_bytes(snapshot_bytes)
        except OSError as exc:
            return _error(f"Failed to write heap snapshot to '{validated_path}': {exc}")
        return {
            "ok": True,
            "path": str(validated_path),
            "bytes": total_bytes,
            "chunks": chunk_count,
        }

    preview = snapshot_text[:MAX_SNAPSHOT_PREVIEW_CHARS]
    return {
        "ok": True,
        "path": None,
        "bytes": total_bytes,
        "chunks": chunk_count,
        "snapshot_preview": preview,
        "preview_truncated": len(snapshot_text) > MAX_SNAPSHOT_PREVIEW_CHARS,
    }
