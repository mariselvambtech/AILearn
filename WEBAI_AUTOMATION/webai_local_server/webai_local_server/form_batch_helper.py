"""
Batch Form Filling & Post-Navigate Page Validation Helpers.

Provides:
- validate_fill_form_fields: Strict schema validation and normalization for fill_form batches.
- execute_fill_form_batch: Fail-fast sequential async batch executor with snapshot-refresh signaling.
- validate_page_post_navigate: Best-effort post-navigation validatePage check with bounded retries.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Awaitable, Callable, Dict, List, Optional

logger = logging.getLogger(__name__)


def _normalize_optional_ref(raw_ref: Any, index: int) -> str:
    """Validate and strip an optional element ref string."""
    if raw_ref is None:
        return ""
    if not isinstance(raw_ref, str):
        raise ValueError(f"fields[{index}]['ref'] must be a string when provided")
    return raw_ref.strip()


def _normalize_optional_target(raw_target: Any, index: int) -> Optional[Any]:
    """Validate and normalize an optional target selector (dict or non-empty string)."""
    if raw_target is None:
        return None
    if isinstance(raw_target, str):
        stripped = raw_target.strip()
        return stripped if stripped else None
    if isinstance(raw_target, dict):
        return dict(raw_target) if raw_target else None
    raise ValueError(f"fields[{index}]['target'] must be a dict or non-empty string")


def validate_fill_form_fields(fields: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Validate and normalize a batch of fill_form field specifications.

    Each item must be a dict containing a scalar ``value`` (non-None) and at least
    one of ``ref`` (non-empty string) or ``target`` (non-empty dict or string).

    Args:
        fields: Raw list of ``{ref|target, value}`` field dictionaries.

    Returns:
        Normalized list of field dictionaries ready for sequential execution.

    Raises:
        ValueError: If ``fields`` is not a non-empty list or any item fails validation.
    """
    if not isinstance(fields, list) or len(fields) == 0:
        raise ValueError("fields must be a non-empty list of field dictionaries")

    normalized: List[Dict[str, Any]] = []
    for idx, item in enumerate(fields):
        if not isinstance(item, dict):
            raise ValueError(f"fields[{idx}] must be a dict, got {type(item).__name__}")

        clean_ref = _normalize_optional_ref(item.get("ref"), idx)
        clean_target = _normalize_optional_target(item.get("target"), idx)
        if not clean_ref and not clean_target:
            raise ValueError(f"fields[{idx}] must include a non-empty 'ref' or 'target'")

        if "value" not in item or item.get("value") is None:
            raise ValueError(f"fields[{idx}] is missing 'value'")

        raw_value = item["value"]
        if isinstance(raw_value, (dict, list, tuple, set)):
            raise ValueError(
                f"fields[{idx}]['value'] must be a scalar value, got {type(raw_value).__name__}"
            )
        clean_value = raw_value if isinstance(raw_value, str) else str(raw_value)

        entry: Dict[str, Any] = {}
        if clean_ref:
            entry["ref"] = clean_ref
        if clean_target is not None:
            entry["target"] = clean_target
        entry["value"] = clean_value

        for extra_key, extra_val in item.items():
            if extra_key not in ("ref", "target", "value"):
                entry[extra_key] = extra_val

        normalized.append(entry)

    return normalized


async def execute_fill_form_batch(
    fields: List[Dict[str, Any]],
    exec_single_fn: Callable[[Dict[str, Any]], Awaitable[Any]],
) -> Dict[str, Any]:
    """
    Validate and sequentially execute a batch of form-fill operations.

    Stops immediately on the first failed field so callers do not continue filling
    against a potentially mutated DOM, and signals ``should_refresh_snapshot=True``.

    Args:
        fields: Raw list of ``{ref|target, value}`` field dictionaries.
        exec_single_fn: Async callable accepting a single normalized field dictionary.

    Returns:
        Result dictionary with ``ok``, ``completed``, ``failed_index``, ``error``,
        ``results``, and (on failure) ``should_refresh_snapshot``.

    Raises:
        ValueError: If ``fields`` is invalid or ``exec_single_fn`` is not callable
            (raised before ``exec_single_fn`` is ever invoked).
    """
    normalized_fields = validate_fill_form_fields(fields)
    if not callable(exec_single_fn):
        raise ValueError("exec_single_fn must be callable")

    results: List[Any] = []
    for idx, field in enumerate(normalized_fields):
        try:
            step_result = await exec_single_fn(field)
        except Exception as exc:
            error_msg = str(exc) or type(exc).__name__
            logger.warning(
                "fill_form batch failed at index %d after %d completed: %s",
                idx,
                idx,
                error_msg,
            )
            return {
                "ok": False,
                "completed": idx,
                "failed_index": idx,
                "error": error_msg,
                "results": results,
                "should_refresh_snapshot": True,
            }

        if isinstance(step_result, dict) and step_result.get("ok") is False:
            error_msg = str(step_result.get("error") or "Field fill returned ok=False")
            logger.warning(
                "fill_form batch reported failure at index %d after %d completed: %s",
                idx,
                idx,
                error_msg,
            )
            return {
                "ok": False,
                "completed": idx,
                "failed_index": idx,
                "error": error_msg,
                "results": results,
                "should_refresh_snapshot": True,
            }

        results.append(step_result)

    return {
        "ok": True,
        "completed": len(results),
        "failed_index": None,
        "error": None,
        "results": results,
    }


async def validate_page_post_navigate(
    send_command_fn: Callable[[str, Dict[str, Any]], Awaitable[Any]],
    expected_url: str,
    *,
    timeout_ms: int = 5000,
    max_attempts: int = 2,
    retry_delay_s: float = 0.2,
) -> Dict[str, Any]:
    """
    Run a best-effort ``validatePage`` check after a ``goto``/``navigate`` command.

    Retries bounded times when ``validatePage`` raises or returns a falsy result,
    logging warnings without crashing the caller.

    Args:
        send_command_fn: Async RPC command sender ``(name, args) -> Any``.
        expected_url: Expected URL substring to pass to ``validatePage``.
        timeout_ms: Per-attempt timeout passed to ``validatePage`` in milliseconds.
        max_attempts: Maximum number of attempts (clamped to >= 1).
        retry_delay_s: Optional delay in seconds between retries.

    Returns:
        Summary dictionary ``{ok, validated, attempts, warning}``.
    """
    if not callable(send_command_fn):
        raise ValueError("send_command_fn must be callable")

    clean_expected = expected_url.strip() if isinstance(expected_url, str) else ""
    if not clean_expected:
        return {
            "ok": True,
            "validated": False,
            "attempts": 0,
            "warning": "skipped: empty expected_url",
        }

    attempts = max(1, int(max_attempts))
    last_warning: Optional[str] = None

    for attempt in range(1, attempts + 1):
        try:
            response = await send_command_fn(
                "validatePage",
                {"expected_url": clean_expected, "timeout_ms": int(timeout_ms)},
            )
            if response is True or (isinstance(response, dict) and response.get("ok") is True):
                return {
                    "ok": True,
                    "validated": True,
                    "attempts": attempt,
                    "warning": None,
                }
            last_warning = f"validatePage returned non-true response: {response!r}"
            logger.warning(
                "Post-navigate validatePage attempt %d/%d warning: %s",
                attempt,
                attempts,
                last_warning,
            )
        except Exception as exc:
            last_warning = str(exc) or type(exc).__name__
            logger.warning(
                "Post-navigate validatePage attempt %d/%d failed: %s",
                attempt,
                attempts,
                last_warning,
            )

        if attempt < attempts and retry_delay_s > 0:
            await asyncio.sleep(retry_delay_s)

    return {
        "ok": False,
        "validated": False,
        "attempts": attempts,
        "warning": last_warning or "validatePage failed",
    }
