"""
Isolated Lighthouse CLI audit wrapper module (Rule 9).

Executes the local ``lighthouse`` CLI (discovered via ``shutil.which("lighthouse")``
or an explicit ``executable_path``) in headless JSON mode without introducing any
Node/Python package installation or mutating core WebAI execution loops.

Enforces Decision 45 fail-closed privacy gating when ``private_task`` is truthy,
validates URL/category/timeout parameters before spawning subprocesses, cleans up
timed-out child processes safely, and normalizes category scores (0..100) and top
failing audits (``score < 0.9``, capped at 15).
"""
from __future__ import annotations

import asyncio
from collections.abc import Sequence
import inspect
import json
import logging
import math
import shutil
from typing import Any, Dict, List, Optional, Tuple
import urllib.parse

_LOGGER = logging.getLogger(__name__)

VALID_CATEGORIES: Tuple[str, ...] = (
    "performance",
    "accessibility",
    "best-practices",
    "seo",
    "pwa",
)
DEFAULT_CATEGORIES: Tuple[str, ...] = (
    "performance",
    "accessibility",
    "best-practices",
    "seo",
)

MIN_TIMEOUT_SEC: int = 1
MAX_TIMEOUT_SEC: int = 300
FAILING_AUDIT_SCORE_THRESHOLD: float = 0.9
MAX_FAILING_AUDITS: int = 15

_PRIVACY_BLOCKED_MSG: str = (
    "Lighthouse audits are disabled during private/auth-marked tasks (Decision 45)."
)
_MISSING_CLI_MSG: str = "Lighthouse CLI ('lighthouse') was not found on PATH."
_DISALLOWED_CONTROL_CHARS: Tuple[str, ...] = ("\r", "\n", "\x00")


def _has_disallowed_control_chars(value: str) -> bool:
    """Return True if ``value`` contains CR, LF, NUL, or other ASCII control characters."""
    if any(ch in value for ch in _DISALLOWED_CONTROL_CHARS):
        return True
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in value)


def _resolve_executable(
    executable_path: Optional[str],
) -> Tuple[Optional[str], Optional[str]]:
    """Validate optional ``executable_path`` or resolve ``lighthouse`` from PATH."""
    if executable_path is None:
        return shutil.which("lighthouse"), None
    if not isinstance(executable_path, str):
        return None, "executable_path must be a string."
    if _has_disallowed_control_chars(executable_path):
        return (
            None,
            "executable_path must not contain CR, LF, NUL, or control characters.",
        )
    clean_exe = executable_path.strip()
    if clean_exe.startswith("-"):
        return None, "executable_path must not start with '-'."
    return (clean_exe or shutil.which("lighthouse")), None


def _validate_url(url: Any) -> Tuple[Optional[str], Optional[str]]:
    """Validate and normalize an HTTP(S) target URL for subprocess execution."""
    if not isinstance(url, str):
        return None, "url must be a non-empty http:// or https:// string."
    if _has_disallowed_control_chars(url):
        return None, "url must not contain CR, LF, NUL, or control characters."
    if url.startswith("-"):
        return None, "url must not start with '-'."

    clean_url = url.strip()
    if not clean_url:
        return None, "url must not be empty."
    if clean_url.startswith("-"):
        return None, "url must not start with '-'."

    try:
        parsed = urllib.parse.urlsplit(clean_url)
        _ = parsed.port
    except ValueError as exc:
        return None, f"Invalid URL: {exc}"

    if parsed.scheme.lower() not in ("http", "https"):
        return None, "url must use the http:// or https:// scheme."
    if not parsed.netloc or not parsed.hostname:
        return None, "url must include a valid host."
    if any(ch.isspace() for ch in parsed.netloc):
        return None, "url host must not contain whitespace."
    return clean_url, None


def _validate_categories(
    categories: Any,
) -> Tuple[Optional[Tuple[str, ...]], Optional[str]]:
    """Validate a non-empty sequence of category names in ``VALID_CATEGORIES``."""
    if isinstance(categories, (str, bytes, bytearray)) or not isinstance(
        categories, Sequence
    ):
        return (
            None,
            "categories must be a non-empty sequence of valid category strings.",
        )
    if len(categories) == 0:
        return None, "categories must not be empty."

    valid_set = frozenset(VALID_CATEGORIES)
    ordered: List[str] = []
    for item in categories:
        if not isinstance(item, str) or item not in valid_set:
            return (
                None,
                f"Invalid Lighthouse category {item!r}; valid categories: {', '.join(VALID_CATEGORIES)}.",
            )
        if item not in ordered:
            ordered.append(item)
    return tuple(ordered), None


def _validate_timeout(timeout_sec: Any) -> Optional[str]:
    """Validate ``timeout_sec`` as an integer in ``[1, 300]``, rejecting booleans."""
    if isinstance(timeout_sec, bool) or not isinstance(timeout_sec, int):
        return (
            f"timeout_sec must be an integer between {MIN_TIMEOUT_SEC} and {MAX_TIMEOUT_SEC}."
        )
    if timeout_sec < MIN_TIMEOUT_SEC or timeout_sec > MAX_TIMEOUT_SEC:
        return (
            f"timeout_sec must be between {MIN_TIMEOUT_SEC} and {MAX_TIMEOUT_SEC}."
        )
    return None


def _decode_output(data: Any) -> str:
    """Decode subprocess stdout/stderr bytes or string safely."""
    if data is None:
        return ""
    if isinstance(data, (bytes, bytearray)):
        return bytes(data).decode("utf-8", errors="replace")
    if isinstance(data, str):
        return data
    return str(data)


async def _terminate_and_reap(proc: Optional[Any]) -> None:
    """Kill a running subprocess if needed and await process exit cleanly."""
    if proc is None:
        return

    returncode = getattr(proc, "returncode", None)
    if not isinstance(returncode, int) or isinstance(returncode, bool):
        kill_fn = getattr(proc, "kill", None)
        if callable(kill_fn):
            try:
                kill_fn()
            except (ProcessLookupError, OSError):
                pass

    wait_fn = getattr(proc, "wait", None)
    if callable(wait_fn):
        try:
            wait_result = wait_fn()
            if inspect.isawaitable(wait_result):
                await wait_result
        except (ProcessLookupError, OSError):
            pass


def _is_finite_number(value: Any) -> bool:
    """Return True if ``value`` is a finite ``int`` or ``float`` (excluding ``bool``)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return math.isfinite(float(value))


def _parse_lighthouse_report(
    stdout_text: str,
) -> Tuple[Optional[Dict[str, int]], Optional[List[Dict[str, Any]]], Optional[str]]:
    """Parse Lighthouse JSON output into 0..100 category scores and top failing audits."""
    if not stdout_text.strip():
        return None, None, "Lighthouse returned empty output instead of JSON."

    try:
        report = json.loads(stdout_text)
    except (json.JSONDecodeError, TypeError, ValueError) as exc:
        return None, None, f"Failed to parse Lighthouse JSON output: {exc}"

    if not isinstance(report, dict):
        return None, None, "Lighthouse JSON output must be a JSON object."

    scores: Dict[str, int] = {}
    raw_categories = report.get("categories")
    if isinstance(raw_categories, dict):
        for cat_key, cat_data in raw_categories.items():
            if not isinstance(cat_data, dict):
                continue
            raw_score = cat_data.get("score")
            if raw_score is None or not _is_finite_number(raw_score):
                continue
            cat_id = str(cat_data.get("id") or cat_key)
            rounded = int(round(float(raw_score) * 100.0))
            scores[cat_id] = max(0, min(100, rounded))

    failing_audits: List[Dict[str, Any]] = []
    raw_audits = report.get("audits")
    if isinstance(raw_audits, dict):
        for audit_key, audit_data in raw_audits.items():
            if not isinstance(audit_data, dict):
                continue
            raw_score = audit_data.get("score")
            if raw_score is None or not _is_finite_number(raw_score):
                continue
            score_val = float(raw_score)
            if score_val >= FAILING_AUDIT_SCORE_THRESHOLD:
                continue
            entry: Dict[str, Any] = {
                "id": str(audit_data.get("id") or audit_key),
                "title": str(audit_data.get("title") or audit_key),
                "score": round(score_val, 4),
            }
            display_value = audit_data.get("displayValue")
            if isinstance(display_value, str) and display_value:
                entry["display_value"] = display_value
            failing_audits.append(entry)

    failing_audits.sort(key=lambda item: (item["score"], item["id"]))
    return scores, failing_audits[:MAX_FAILING_AUDITS], None


async def run_lighthouse_audit(
    url: str,
    *,
    categories: Sequence[str] = (
        "performance",
        "accessibility",
        "best-practices",
        "seo",
    ),
    private_task: bool = False,
    timeout_sec: int = 60,
    executable_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Run a headless Lighthouse CLI audit against ``url`` and return normalized results.

    Enforces Decision 45 privacy gating first, validates all arguments prior to
    process creation, degrades gracefully when ``lighthouse`` is missing on PATH,
    kills/reaps the subprocess on timeout, and returns category scores (0..100)
    alongside the lowest-scoring failing audits (``score < 0.9``, top 15).
    """
    if private_task:
        return {
            "ok": False,
            "privacy_blocked": True,
            "available": bool(shutil.which("lighthouse")),
            "error": _PRIVACY_BLOCKED_MSG,
        }

    exe, exe_err = _resolve_executable(executable_path)
    if exe_err is not None:
        return {
            "ok": False,
            "available": bool(shutil.which("lighthouse")),
            "error": exe_err,
        }

    available = bool(exe)

    clean_url, url_err = _validate_url(url)
    if url_err is not None or clean_url is None:
        return {
            "ok": False,
            "available": available,
            "error": url_err or "Invalid url.",
        }

    cats, cat_err = _validate_categories(categories)
    if cat_err is not None or cats is None:
        return {
            "ok": False,
            "available": available,
            "error": cat_err or "Invalid categories.",
        }

    timeout_err = _validate_timeout(timeout_sec)
    if timeout_err is not None:
        return {
            "ok": False,
            "available": available,
            "error": timeout_err,
        }

    if not exe:
        return {
            "ok": False,
            "available": False,
            "error": _MISSING_CLI_MSG,
        }

    proc: Optional[asyncio.subprocess.Process] = None
    try:
        proc = await asyncio.create_subprocess_exec(
            exe,
            clean_url,
            "--output=json",
            "--output-path=stdout",
            "--quiet",
            "--chrome-flags=--headless",
            f"--only-categories={','.join(cats)}",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout_bytes, stderr_bytes = await asyncio.wait_for(
            proc.communicate(),
            timeout=float(timeout_sec),
        )
    except (asyncio.TimeoutError, TimeoutError):
        await _terminate_and_reap(proc)
        return {
            "ok": False,
            "available": True,
            "error": f"Lighthouse audit timed out after {timeout_sec}s.",
        }
    except asyncio.CancelledError:
        await _terminate_and_reap(proc)
        raise
    except OSError as exc:
        _LOGGER.warning("Failed to execute Lighthouse CLI: %s", exc)
        await _terminate_and_reap(proc)
        return {
            "ok": False,
            "available": True,
            "error": f"Failed to execute Lighthouse CLI: {exc}",
        }

    returncode = getattr(proc, "returncode", 0)
    if isinstance(returncode, int) and not isinstance(returncode, bool) and returncode != 0:
        err_text = _decode_output(stderr_bytes).strip() or _decode_output(stdout_bytes).strip()
        detail = err_text[:500]
        msg = (
            f"Lighthouse exited with status {returncode}: {detail}"
            if detail
            else f"Lighthouse exited with status {returncode}."
        )
        return {
            "ok": False,
            "available": True,
            "error": msg,
        }

    stdout_text = _decode_output(stdout_bytes)
    scores, failing_audits, parse_err = _parse_lighthouse_report(stdout_text)
    if parse_err is not None or scores is None or failing_audits is None:
        return {
            "ok": False,
            "available": True,
            "error": parse_err or "Failed to parse Lighthouse JSON output.",
        }

    return {
        "ok": True,
        "available": True,
        "url": clean_url,
        "scores": scores,
        "failing_audits": failing_audits,
    }
