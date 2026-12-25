"""
Per-site timeout/wait profile loader, resolver, and HITL-checkpoint download helper.

Provides domain-hierarchical defaults (``DEFAULT_SITE_CONFIG`` -> ``default`` ->
parent domain -> exact host -> ``action_type`` -> step override) loaded from local
JSON profiles or environment variables, graceful timeout suggestion math, and
checkpointed download waits with optional HITL user continuation prompts.
"""
from __future__ import annotations

import asyncio
import copy
import json
import logging
import math
import os
from pathlib import Path
import time
from typing import Any, Dict, List, Optional, Tuple, Union
from urllib.parse import urlsplit

logger = logging.getLogger("site_config")

DEFAULT_SITE_CONFIG: Dict[str, Any] = {
    "page_load_timeout_ms": 30000,
    "networkidle_timeout_ms": 5000,
    "action_timeout_ms": 15000,
    "download_timeout_ms": 60000,
    "download_prompt_after_ms": 120000,
    "wait_until": "domcontentloaded",
    "post_tab_switch_wait": True,
}

_CONTINUE_DECISIONS = frozenset({"continue", "wait", "resume", "extend", "yes"})


def _normalize_profile_dict(raw_map: Any) -> Dict[str, Dict[str, Any]]:
    """Filter and normalize a raw JSON mapping into ``{lowercase_host: profile_dict}``."""
    if not isinstance(raw_map, dict):
        return {}
    normalized: Dict[str, Dict[str, Any]] = {}
    for raw_key, raw_val in raw_map.items():
        if not isinstance(raw_key, str) or not isinstance(raw_val, dict):
            continue
        clean_key = raw_key.strip().lower().lstrip(".")
        if clean_key:
            normalized[clean_key] = copy.deepcopy(raw_val)
    return normalized


def load_site_profiles(
    config_path: Optional[Union[str, Path]] = None,
) -> Dict[str, Dict[str, Any]]:
    """
    Load per-site timeout/wait profiles from an explicit path, ``WEBAI_SITE_CONFIG_PATH``,
    or inline JSON in ``WEBAI_SITE_CONFIG_JSON``.

    Degrades gracefully to ``{}`` on missing files or corrupt/non-dict JSON.
    """
    candidate_path: Optional[Union[str, Path]] = config_path
    if candidate_path is None:
        env_path = os.getenv("WEBAI_SITE_CONFIG_PATH", "").strip()
        if env_path:
            candidate_path = env_path

    if candidate_path is not None:
        try:
            resolved = Path(candidate_path).expanduser()
            if not resolved.exists() or not resolved.is_file():
                return {}
            parsed = json.loads(resolved.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
            logger.warning("Failed to load site profiles from '%s': %s", candidate_path, exc)
            return {}
        if not isinstance(parsed, dict):
            logger.warning("Site config at '%s' is not a JSON object; ignoring.", candidate_path)
            return {}
        return _normalize_profile_dict(parsed)

    inline_json = os.getenv("WEBAI_SITE_CONFIG_JSON", "").strip()
    if inline_json:
        try:
            parsed_inline = json.loads(inline_json)
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            logger.warning("Invalid WEBAI_SITE_CONFIG_JSON payload: %s", exc)
            return {}
        if not isinstance(parsed_inline, dict):
            logger.warning("WEBAI_SITE_CONFIG_JSON must decode to a JSON object; ignoring.")
            return {}
        return _normalize_profile_dict(parsed_inline)

    return {}


def _extract_hostname(url: str) -> str:
    """Safely extract lowercase hostname without port from a URL string."""
    if not isinstance(url, str):
        return ""
    raw = url.strip()
    if not raw or "\x00" in raw:
        return ""
    try:
        parsed = urlsplit(raw)
        if not parsed.hostname and "://" not in raw and "/" not in raw.split(":")[0]:
            parsed = urlsplit(f"https://{raw}")
        host = (parsed.hostname or "").strip().lower().rstrip(".")
        return host
    except ValueError:
        return ""


def _domain_lookup_chain(host: str) -> List[str]:
    """Return domain match keys ordered from broadest parent domain to exact ``host``."""
    if not host:
        return []
    parts = [p for p in host.split(".") if p]
    if not parts:
        return []
    if len(parts) == 1:
        return [parts[0]]
    chain: List[str] = []
    for idx in range(len(parts) - 2, -1, -1):
        chain.append(".".join(parts[idx:]))
    return chain


def _apply_profile_layer(
    config: Dict[str, Any],
    merged_steps: Dict[str, Dict[str, Any]],
    profile: Optional[Dict[str, Any]],
) -> None:
    """Merge non-step fields into ``config`` and step overrides into ``merged_steps``."""
    if not isinstance(profile, dict):
        return
    for key, value in profile.items():
        if key == "steps":
            if isinstance(value, dict):
                for s_key, s_override in value.items():
                    if isinstance(s_key, str) and isinstance(s_override, dict):
                        target_step = merged_steps.setdefault(s_key, {})
                        target_step.update(copy.deepcopy(s_override))
        else:
            config[key] = copy.deepcopy(value)


def resolve_site_config(
    url: str,
    *,
    step_key: Optional[str] = None,
    action_type: Optional[str] = None,
    profiles: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Resolve effective timeout and wait settings for ``url``.

    Precedence (least -> most specific):
      1) ``DEFAULT_SITE_CONFIG``
      2) ``profiles["default"]``
      3) Parent domain match (e.g. ``sairam.edu.in`` for ``ece.sairam.edu.in``)
      4) Exact host match (``ece.sairam.edu.in``)
      5) Action-type override (``action_type == "download"`` applies ``download_timeout_ms`` as ``timeout_ms``)
      6) Step-level override from ``matched_profile.get("steps", {}).get(step_key)``
    """
    resolved: Dict[str, Any] = copy.deepcopy(DEFAULT_SITE_CONFIG)
    raw_profiles = _normalize_profile_dict(profiles) if profiles is not None else load_site_profiles()
    merged_steps: Dict[str, Dict[str, Any]] = {}

    if "default" in raw_profiles:
        _apply_profile_layer(resolved, merged_steps, raw_profiles["default"])

    host = _extract_hostname(url)
    for domain_key in _domain_lookup_chain(host):
        if domain_key != "default" and domain_key in raw_profiles:
            _apply_profile_layer(resolved, merged_steps, raw_profiles[domain_key])

    if (action_type or "").strip().lower() == "download":
        if "timeout_ms" not in resolved:
            resolved["timeout_ms"] = resolved.get(
                "download_timeout_ms", DEFAULT_SITE_CONFIG["download_timeout_ms"]
            )

    if step_key and step_key in merged_steps:
        resolved.update(copy.deepcopy(merged_steps[step_key]))

    resolved.pop("steps", None)
    return resolved


def suggest_timeout_override(
    elapsed_ms: int,
    buffer_factor: float = 1.2,
    min_timeout_ms: int = 30000,
) -> int:
    """
    Compute a suggested timeout override (rounded up to the nearest 5000 ms)
    so callers can prompt a human before saving to ``site_configs`` or ``site_profiles.json``.
    """
    if isinstance(buffer_factor, bool) or buffer_factor <= 0:
        raise ValueError(f"buffer_factor must be > 0, got {buffer_factor!r}.")
    safe_elapsed = max(0, int(elapsed_ms))
    safe_min = max(5000, int(min_timeout_ms))
    target_ms = max(safe_min, int(math.ceil(safe_elapsed * float(buffer_factor))))
    return ((target_ms + 4999) // 5000) * 5000


def _format_elapsed_sec(elapsed_ms: int) -> Union[int, float]:
    """Format elapsed duration concisely for HITL user check-in prompts."""
    sec = elapsed_ms / 1000.0
    if sec >= 10.0:
        return int(round(sec))
    return round(sec, 1)


def _is_continue_decision(decision_payload: Any) -> bool:
    """Interpret HITL resolution dictionary and return True if waiting should continue."""
    if not isinstance(decision_payload, dict):
        return False
    for key in ("action", "decision", "status", "choice"):
        raw = decision_payload.get(key)
        if isinstance(raw, str):
            norm = raw.strip().lower()
            if norm in _CONTINUE_DECISIONS:
                return True
            if norm in ("stop", "cancel", "abort", "no"):
                return False
    if "continue" in decision_payload:
        return bool(decision_payload.get("continue"))
    return False


async def _cancel_download_safely(download: Any, download_task: asyncio.Task[Any]) -> None:
    """Cancel an in-flight Playwright download and task without leaking exceptions."""
    if not download_task.done():
        download_task.cancel()
        try:
            await download_task
        except (asyncio.CancelledError, Exception):
            pass
    cancel_fn = getattr(download, "cancel", None)
    if callable(cancel_fn):
        try:
            await cancel_fn()
        except (AttributeError, RuntimeError, TypeError, OSError):
            pass


async def wait_for_download_with_hitl(
    download: Any,
    *,
    site_config: Dict[str, Any],
    hitl_plugin: Optional[Any] = None,
    page: Optional[Any] = None,
    step_name: str = "file download",
) -> Dict[str, Any]:
    """
    Wait for a Playwright ``Download`` in checkpoints of ``download_prompt_after_ms``
    (capped by ``download_timeout_ms`` before any HITL extension is granted).

    Prompts the user via ``hitl_plugin.trigger_intervention(page, payload)`` when a
    checkpoint elapses while the download is still active, extending or cancelling cleanly
    based on the human decision, and returning ``suggested_timeout_ms`` without mutating
    any persistent config file.
    """
    checkpoint_ms = max(
        1,
        int(site_config.get("download_prompt_after_ms", DEFAULT_SITE_CONFIG["download_prompt_after_ms"])),
    )
    hard_cap_ms = max(
        1,
        int(site_config.get("download_timeout_ms", DEFAULT_SITE_CONFIG["download_timeout_ms"])),
    )

    started = time.monotonic()
    download_task: asyncio.Task[Any] = asyncio.ensure_future(download.path())
    extensions_granted = 0

    try:
        while True:
            slice_ms = checkpoint_ms if extensions_granted > 0 else min(checkpoint_ms, hard_cap_ms)
            done, _ = await asyncio.wait({download_task}, timeout=slice_ms / 1000.0)
            elapsed_ms = max(0, int(round((time.monotonic() - started) * 1000)))
            suggested_ms = suggest_timeout_override(elapsed_ms)

            if download_task in done:
                dl_path = download_task.result()
                return {
                    "success": True,
                    "status": "completed",
                    "path": str(dl_path) if dl_path is not None else "",
                    "elapsed_ms": elapsed_ms,
                    "suggested_timeout_ms": suggested_ms,
                }

            if hitl_plugin is None:
                await _cancel_download_safely(download, download_task)
                return {
                    "success": False,
                    "status": "timeout",
                    "path": None,
                    "elapsed_ms": elapsed_ms,
                    "suggested_timeout_ms": suggested_ms,
                }

            elapsed_sec = _format_elapsed_sec(elapsed_ms)
            prompt_msg = (
                f"Hey boss, '{step_name}' is taking longer than expected "
                f"({elapsed_sec}s elapsed). Do you want to continue waiting or stop?"
            )
            payload = {
                "type": "download_checkpoint",
                "step_name": step_name,
                "elapsed_ms": elapsed_ms,
                "elapsed_sec": elapsed_sec,
                "suggested_timeout_ms": suggested_ms,
                "message": prompt_msg,
                "options": ["continue", "stop"],
            }
            resolution = await hitl_plugin.trigger_intervention(page, payload)

            # Check if download completed while waiting for user input
            if download_task.done():
                elapsed_ms = max(0, int(round((time.monotonic() - started) * 1000)))
                dl_path = download_task.result()
                return {
                    "success": True,
                    "status": "completed",
                    "path": str(dl_path) if dl_path is not None else "",
                    "elapsed_ms": elapsed_ms,
                    "suggested_timeout_ms": suggest_timeout_override(elapsed_ms),
                }

            if _is_continue_decision(resolution):
                extensions_granted += 1
                continue

            await _cancel_download_safely(download, download_task)
            return {
                "success": False,
                "status": "cancelled_by_user",
                "path": None,
                "elapsed_ms": elapsed_ms,
                "suggested_timeout_ms": suggested_ms,
            }
    except asyncio.CancelledError:
        await _cancel_download_safely(download, download_task)
        raise
    except (AttributeError, TypeError, ValueError, RuntimeError, OSError) as exc:
        elapsed_ms = max(0, int(round((time.monotonic() - started) * 1000)))
        await _cancel_download_safely(download, download_task)
        return {
            "success": False,
            "status": "error",
            "path": None,
            "error": f"{type(exc).__name__}: {exc}",
            "elapsed_ms": elapsed_ms,
            "suggested_timeout_ms": suggest_timeout_override(elapsed_ms),
        }
